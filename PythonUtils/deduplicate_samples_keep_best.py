"""Remove duplicate samples within a FiftyOne dataset.

Samples are grouped by the value of a given field (default: ``filepath``).
For each group with more than one sample, the "best" sample is selected with
the following criteria (in order):

1. The sample that has ``ground_truth`` labels (the one with the highest
   number of ground truth detections).
2. If several samples have ground truth, the one with the highest number of
   label tags (tags set on the individual detections).
3. If still tied, the one with the highest number of sample tags. In that
   case the sample tags of the other samples are merged into the best sample
   (unless ``--no-sample-tag-merge`` is provided).
4. If all the previous criteria are tied, the sample with the oldest
   ``created_at`` date is kept. If the creation dates are also tied, the
   sample with the oldest ``last_modified_at`` date is kept.

Special case: when **no** sample of a group has ground truth annotations,
the annotation-related criteria are all tied, so the best sample is the one
with the most sample tags, then the oldest creation date, then the oldest
last modification date. The rejection reasons reflect this case (e.g.
"no ground_truth annotations, less sample tags").

The non-best samples are marked with additional sample fields ``DUPLICATE_OF``
(the sample id of the best sample) and ``DUPLICATE_REASON`` (why the sample
was not selected as the best), unless ``--no-marking`` is provided. The
non-best samples can also optionally be removed (``--remove-samples``). A
JSON report can also be written (``--report``).
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import fiftyone as fo

DEFAULT_FIELD = "filepath"
DUPLICATE_OF_FIELD = "DUPLICATE_OF"
DUPLICATE_REASON_FIELD = "DUPLICATE_REASON"
GROUND_TRUTH_FIELD = "ground_truth"
TAGS_FIELD = "tags"

REASON_NO_GROUND_TRUTH = "no ground_truth annotations"
REASON_FEWER_LABELS = "{g} ground_truth annotations which is less than {n}"
REASON_FEWER_LABEL_TAGS = "{g} label tags on ground_truth which is less than {n}"
REASON_FEWER_SAMPLE_TAGS = "Same ground truth annotation but less sample tags"
REASON_ALL_TIED = (
    "All criteria tied, kept the sample with the oldest creation/modification date"
)
REASON_NO_GT_FEWER_SAMPLE_TAGS = "no ground_truth annotations, less sample tags"
REASON_NO_GT_ALL_TIED = (
    "no ground_truth annotations, all criteria tied, kept the sample with "
    "the oldest creation/modification date"
)


@dataclass
class SampleInfo:
    """In-memory summary of a sample, used to rank duplicates."""

    sample_id: str
    field_value: Any
    created_at: datetime | None
    last_modified_at: datetime | None
    has_ground_truth: bool
    num_labels: int
    num_label_tags: int
    sample_tags: list[str]

    def tie_break_key(self) -> tuple[int, int, int, bool, datetime, bool, datetime]:
        """Sort key ranking samples best-first, ties broken by oldest dates.

        When all samples lack ground truth annotations, the label criteria are
        always tied (0 for every sample), so the key naturally reduces to the
        sample tags count, then the oldest creation date, then the oldest
        last modification date.
        """
        return (
            -self.num_labels,
            -self.num_label_tags,
            -len(self.sample_tags),
            self.created_at is None,
            self.created_at,  # type: ignore[operator]
            self.last_modified_at is None,
            self.last_modified_at,  # type: ignore[operator]
        )


@dataclass
class DuplicateGroup:
    """A group of samples sharing the same field value."""

    field_value: Any
    best: SampleInfo
    duplicates: list[SampleInfo]
    reasons: dict[str, str]
    merged_sample_tags: list[str] | None = None


def parse_args() -> argparse.Namespace:
    """Build the CLI argument parser and parse the command line."""
    parser = argparse.ArgumentParser(
        description=(
            "Remove duplicate samples within a fiftyone dataset. Samples "
            "sharing the same value for a field (default: filepath) are "
            "grouped and only the 'best' sample is kept."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "dataset_name",
        type=str,
        help="The name of the fiftyone dataset to process",
    )
    parser.add_argument(
        "-f",
        "--field",
        type=str,
        default=DEFAULT_FIELD,
        help="Sample field used to detect duplicates (samples sharing the same value)",
    )
    parser.add_argument(
        "--remove-samples",
        action="store_true",
        default=False,
        help="Remove the non-best samples from the dataset",
    )
    parser.add_argument(
        "--no-sample-tag-merge",
        action="store_true",
        default=False,
        help=(
            "Do not merge the sample tags of the non-best samples into the "
            "best sample (only applies when sample tags is the deciding criterion)"
        ),
    )
    parser.add_argument(
        "--no-marking",
        action="store_true",
        default=False,
        help=(
            f"Do not set the {DUPLICATE_OF_FIELD} and {DUPLICATE_REASON_FIELD} "
            "sample fields on the non-best samples"
        ),
    )
    parser.add_argument(
        "-r",
        "--report",
        type=Path,
        default=None,
        help="Path of the JSON report to write. If None, no report is written",
    )
    return parser.parse_args()


def collect_sample_infos(dataset: fo.Dataset, field: str) -> list[SampleInfo]:
    """Read the samples of the dataset and build their ranking summaries."""
    sample_ids: list[str] = dataset.values("id")
    field_values: list[Any] = dataset.values(field)
    created_at_values: list[datetime | None] = dataset.values("created_at")
    last_modified_at_values: list[datetime | None] = dataset.values("last_modified_at")
    sample_tags_list: list[list[str]] = dataset.values(TAGS_FIELD)
    detections_per_sample: list[Any] = dataset.values(
        f"{GROUND_TRUTH_FIELD}.detections"
    )

    sample_infos: list[SampleInfo] = []
    for sample_id, field_value, created_at, last_modified_at, tags, detections in zip(
        sample_ids,
        field_values,
        created_at_values,
        last_modified_at_values,
        sample_tags_list,
        detections_per_sample,
    ):
        has_ground_truth = bool(detections)
        num_labels = len(detections) if detections else 0
        num_label_tags = sum(len(d.tags) for d in detections) if detections else 0
        sample_infos.append(
            SampleInfo(
                sample_id=sample_id,
                field_value=field_value,
                created_at=created_at,
                last_modified_at=last_modified_at,
                has_ground_truth=has_ground_truth,
                num_labels=num_labels,
                num_label_tags=num_label_tags,
                sample_tags=list(tags) if tags else [],
            )
        )
    return sample_infos


def group_samples(
    sample_infos: list[SampleInfo],
) -> dict[Any, list[SampleInfo]]:
    """Group the sample summaries by their field value."""
    groups: dict[Any, list[SampleInfo]] = defaultdict(list)
    for sample_info in sample_infos:
        if sample_info.field_value is None:
            # Samples without a value for the deduplication field are ignored
            continue
        groups[sample_info.field_value].append(sample_info)
    return groups


def not_best_reason(
    candidate: SampleInfo, best: SampleInfo, all_no_ground_truth: bool
) -> str:
    """Explain why `candidate` was not selected as the best sample."""
    if all_no_ground_truth:
        if len(candidate.sample_tags) < len(best.sample_tags):
            return REASON_NO_GT_FEWER_SAMPLE_TAGS
        return REASON_NO_GT_ALL_TIED
    if not candidate.has_ground_truth:
        return REASON_NO_GROUND_TRUTH
    if candidate.num_labels < best.num_labels:
        return REASON_FEWER_LABELS.format(g=candidate.num_labels, n=best.num_labels)
    if candidate.num_label_tags < best.num_label_tags:
        return REASON_FEWER_LABEL_TAGS.format(
            g=candidate.num_label_tags, n=best.num_label_tags
        )
    if len(candidate.sample_tags) < len(best.sample_tags):
        return REASON_FEWER_SAMPLE_TAGS
    return REASON_ALL_TIED


def resolve_group(field_value: Any, samples: list[SampleInfo]) -> DuplicateGroup:
    """Select the best sample of a group and compute the rejection reasons."""
    # Ties are broken by the oldest `created_at` then `last_modified_at` dates.
    # When no sample has ground truth annotations, the label criteria are all
    # tied, so the selection relies on sample tags and the dates.
    all_no_ground_truth = not any(sample.has_ground_truth for sample in samples)
    best = min(samples, key=lambda sample: sample.tie_break_key())
    others = [sample for sample in samples if sample.sample_id != best.sample_id]
    reasons = {
        sample.sample_id: not_best_reason(sample, best, all_no_ground_truth)
        for sample in others
    }
    return DuplicateGroup(
        field_value=field_value, best=best, duplicates=others, reasons=reasons
    )


def merge_sample_tags(dataset: fo.Dataset, groups: list[DuplicateGroup]) -> None:
    """Merge the sample tags of the non-best samples into the best samples."""
    tags_by_sample_id: dict[str, list[str]] = {}
    for group in groups:
        merged_tags = set(group.best.sample_tags)
        for duplicate in group.duplicates:
            merged_tags.update(duplicate.sample_tags)
        merged_tags = sorted(merged_tags)
        if merged_tags != sorted(group.best.sample_tags):
            group.merged_sample_tags = merged_tags
            tags_by_sample_id[group.best.sample_id] = merged_tags

    if tags_by_sample_id:
        dataset.set_values(TAGS_FIELD, tags_by_sample_id, key_field="id")


def mark_duplicates(
    dataset: fo.Dataset, groups: list[DuplicateGroup]
) -> tuple[int, int]:
    """Mark the non-best samples with DUPLICATE_OF and DUPLICATE_REASON fields."""
    duplicate_of_by_sample_id = {
        duplicate.sample_id: group.best.sample_id
        for group in groups
        for duplicate in group.duplicates
    }
    reason_by_sample_id = {
        duplicate.sample_id: group.reasons[duplicate.sample_id]
        for group in groups
        for duplicate in group.duplicates
    }
    if duplicate_of_by_sample_id:
        dataset.set_values(
            DUPLICATE_OF_FIELD, duplicate_of_by_sample_id, key_field="id"
        )
        dataset.set_values(DUPLICATE_REASON_FIELD, reason_by_sample_id, key_field="id")
    return len(duplicate_of_by_sample_id), len(reason_by_sample_id)


def remove_duplicates(dataset: fo.Dataset, groups: list[DuplicateGroup]) -> int:
    """Remove the non-best samples from the dataset."""
    duplicate_ids = [
        duplicate.sample_id for group in groups for duplicate in group.duplicates
    ]
    if duplicate_ids:
        dataset.delete_samples(duplicate_ids)
    return len(duplicate_ids)


def build_report(
    dataset_name: str,
    field: str,
    num_samples: int,
    groups: list[DuplicateGroup],
    num_marked: int,
    num_removed: int,
) -> dict[str, Any]:
    """Build the JSON-serializable report of the deduplication."""
    groups_payload: list[dict[str, Any]] = []
    for group in groups:
        groups_payload.append(
            {
                "field_value": str(group.field_value),
                "best_sample_id": group.best.sample_id,
                "best_num_ground_truth_labels": group.best.num_labels,
                "best_num_label_tags": group.best.num_label_tags,
                "best_sample_tags": sorted(group.best.sample_tags),
                "merged_sample_tags": group.merged_sample_tags,
                "duplicates": [
                    {
                        "sample_id": duplicate.sample_id,
                        "reason": group.reasons[duplicate.sample_id],
                    }
                    for duplicate in group.duplicates
                ],
            }
        )

    return {
        "dataset": dataset_name,
        "field": field,
        "num_samples": num_samples,
        "num_duplicate_groups": len(groups),
        "num_duplicates": sum(len(group.duplicates) for group in groups),
        "num_marked": num_marked,
        "num_removed": num_removed,
        "groups": groups_payload,
    }


def deduplicate(
    dataset_name: str,
    field: str = DEFAULT_FIELD,
    remove_samples: bool = False,
    no_sample_tag_merge: bool = False,
    no_marking: bool = False,
    report: Path | None = None,
) -> dict[str, Any]:
    """Deduplicate the dataset and return the summary report payload."""
    dataset = fo.load_dataset(dataset_name)
    num_samples = dataset.count()

    sample_infos = collect_sample_infos(dataset, field)
    groups_by_value = group_samples(sample_infos)
    groups = [
        resolve_group(field_value, samples)
        for field_value, samples in sorted(
            groups_by_value.items(), key=lambda item: str(item[0])
        )
        if len(samples) > 1
    ]

    num_duplicates = sum(len(group.duplicates) for group in groups)
    print(
        f"Found {num_duplicates} duplicate sample(s) in {len(groups)} group(s) "
        f"of the dataset '{dataset_name}' ({num_samples} samples)"
    )

    if not no_sample_tag_merge:
        merge_sample_tags(dataset, groups)

    num_marked = 0
    if not no_marking and not remove_samples:
        num_marked, num_reasons = mark_duplicates(dataset, groups)
        print(
            f"Marked {num_marked} duplicate sample(s) with {DUPLICATE_OF_FIELD} "
            f"and {num_reasons} reason(s) with {DUPLICATE_REASON_FIELD}"
        )
    elif not no_marking and remove_samples:
        print(
            f"Skipping {DUPLICATE_OF_FIELD} and {DUPLICATE_REASON_FIELD} "
            "marking because --remove-samples was provided"
        )

    num_removed = 0
    if remove_samples:
        num_removed = remove_duplicates(dataset, groups)
        print(f"Removed {num_removed} duplicate sample(s)")

    report_payload = build_report(
        dataset_name=dataset_name,
        field=field,
        num_samples=num_samples,
        groups=groups,
        num_marked=num_marked,
        num_removed=num_removed,
    )

    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        print(f"Report written to {report}")

    return report_payload


def main() -> None:
    """Run the deduplication from the command line arguments."""
    args = parse_args()
    deduplicate(
        dataset_name=args.dataset_name,
        field=args.field,
        remove_samples=args.remove_samples,
        no_sample_tag_merge=args.no_sample_tag_merge,
        no_marking=args.no_marking,
        report=args.report,
    )


if __name__ == "__main__":
    main()
