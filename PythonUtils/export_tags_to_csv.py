"""Export sample tags and label tags of a fiftyone dataset to a CSV file.

The CSV has one row per sample with:
- a ``sample_id`` column (to be able to match the row back to fiftyone),
- a ``filepath`` column,
- one column per distinct **sample tag**, filled with ``1`` if the sample has
  the tag, ``0`` otherwise,
- one column per distinct **label tag**, filled with ``1`` if at least one
  label of the sample carries the tag, ``0`` otherwise. Label tags are the
  union of the tags of every label of the sample, across all label fields
  (ground_truth, predictions, ...).

Example (inside the ``img-ann-fiftyone`` container):

    docker exec -it img-ann-fiftyone python3 /home/PythonUtils/export_tags_to_csv.py \\
        my_dataset -o /home/local_images/exports/my_dataset_tags.csv
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

import fiftyone as fo

DEFAULT_OUTPUT_DIR = Path("/home/local_images/exports/tags_csv")

# Attribute name holding the label list for each "list of labels" type
# (e.g. fo.Detections stores its labels in ``.detections``). Scalar label
# types (Classification, Regression, ...) are handled through ``.tags``.
LABEL_LIST_ATTRIBUTES = ("detections", "classifications", "polylines", "keypoints")


def get_label_field_names(dataset: fo.Dataset) -> list[str]:
    """Return the names of all sample fields holding fiftyone labels."""
    label_field_names: list[str] = []
    for field_name, field in dataset.get_field_schema(flat=True).items():
        # ``document_type`` on recent fiftyone versions,
        # ``embedded_doc_type`` on older ones
        doc_type = getattr(field, "document_type", None) or getattr(
            field, "embedded_doc_type", None
        )
        if doc_type is not None and issubclass(doc_type, fo.Label):
            label_field_names.append(field_name)
    return label_field_names


def extract_label_tags(label: Any) -> set[str]:
    """Collect the tags of a single label object (or None).

    Handles both list-of-labels types (Detections, Classifications, ...) and
    scalar label types (Classification, ...).
    """
    tags: set[str] = set()
    if label is None:
        return tags
    for attribute in LABEL_LIST_ATTRIBUTES:
        for item in getattr(label, attribute, None) or []:
            tags.update(item.tags or [])
    if not tags:
        # Scalar label type (or empty label list)
        tags.update(getattr(label, "tags", None) or [])
    return tags


def collect_label_tags_per_sample(
    dataset: fo.Dataset, label_fields: list[str], num_samples: int
) -> list[set[str]]:
    """Return, for each sample, the set of all tags found on its labels."""
    per_sample_tags: list[set[str]] = [set() for _ in range(num_samples)]
    for field_name in label_fields:
        labels_per_sample = dataset.values(field_name)
        for sample_index, label in enumerate(labels_per_sample):
            per_sample_tags[sample_index].update(extract_label_tags(label))
    return per_sample_tags


def build_tag_columns(
    sample_tags_per_sample: list[list[str]],
    label_tags_per_sample: list[set[str]],
) -> tuple[list[str], list[str]]:
    """Return the (sample tag columns, label tag columns) of the CSV.

    Columns are sorted alphabetically. If a tag name exists both as a sample
    tag and as a label tag, the columns are prefixed with ``sample:`` and
    ``label:`` to avoid a name collision.
    """
    sample_tags = {tag for tags in sample_tags_per_sample for tag in tags}
    label_tags = {tag for tags in label_tags_per_sample for tag in tags}
    collision = sample_tags & label_tags
    if collision:
        sample_tags = {f"sample:{t}" if t in collision else t for t in sample_tags}
        label_tags = {f"label:{t}" if t in collision else t for t in label_tags}
    return sorted(sample_tags), sorted(label_tags)


def export_tags_to_csv(
    dataset_name: str,
    output_file: Path,
    label_fields: list[str] | None = None,
    delimiter: str = ";",
) -> Path:
    """Write the tags CSV of ``dataset_name`` and return the output path."""
    dataset = fo.load_dataset(dataset_name)

    if label_fields is None:
        label_fields = get_label_field_names(dataset)
    print(f"Label fields scanned for tags: {label_fields}")

    sample_ids = dataset.values("id")
    filepaths = dataset.values("filepath")
    sample_tags_per_sample: list[list[str]] = [
        list(tags) for tags in dataset.values("tags")
    ]
    label_tags_per_sample = collect_label_tags_per_sample(
        dataset, label_fields, num_samples=len(sample_ids)
    )

    sample_tag_columns, label_tag_columns = build_tag_columns(
        sample_tags_per_sample, label_tags_per_sample
    )

    header = ["sample_id", "filepath", *sample_tag_columns, *label_tag_columns]
    sample_tag_set_per_sample = [set(tags) for tags in sample_tags_per_sample]

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file, delimiter=delimiter)
        writer.writerow(header)
        for row_index, sample_id in enumerate(sample_ids):
            sample_tag_set = sample_tag_set_per_sample[row_index]
            label_tag_set = label_tags_per_sample[row_index]
            row = [sample_id, filepaths[row_index]]
            row += [int(tag in sample_tag_set) for tag in sample_tag_columns]
            row += [int(tag in label_tag_set) for tag in label_tag_columns]
            writer.writerow(row)

    print(
        f"Exported {len(sample_ids)} samples "
        f"({len(sample_tag_columns)} sample tags, "
        f"{len(label_tag_columns)} label tags) to {output_file}"
    )
    return output_file


def parse_args() -> argparse.Namespace:
    """Build the CLI argument parser and parse the command line."""
    parser = argparse.ArgumentParser(
        description=(
            "Export a CSV listing the samples of a fiftyone dataset with "
            "their sample tags and label tags (one-hot encoded columns)."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "dataset_name",
        type=str,
        help="The name of the fiftyone dataset to export",
    )
    parser.add_argument(
        "-o",
        "--output-file",
        type=Path,
        default=None,
        help="The path of the CSV file to write. If none, then written in the default export directory",
    )
    parser.add_argument(
        "-l",
        "--label-field",
        action="append",
        type=str,
        default=None,
        help=(
            "A label field to scan for tags. Repeatable. "
            "If none, all label fields of the dataset are scanned"
        ),
    )
    parser.add_argument(
        "-d",
        "--delimiter",
        type=str,
        default=";",
        help="CSV column delimiter",
    )
    return parser.parse_args()


def main() -> None:
    """Run the export from the command line arguments."""
    args = parse_args()
    output_file = args.output_file
    if output_file is None:
        output_file = DEFAULT_OUTPUT_DIR / f"{args.dataset_name}_tags.csv"
    export_tags_to_csv(args.dataset_name, output_file, args.label_field)


if __name__ == "__main__":
    main()
