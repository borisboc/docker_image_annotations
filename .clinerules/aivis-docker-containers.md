---
description: Rules concerning docker containers of this project
author: AI-VISION
version: 1.0
category: "Language-Specific"
tags: ["docker", "container", "python", "cli"]
globs: ["Dockerfile", "Dockerfile", "compose_local_files.yaml", "*.py"]
---

## Context and usage

 - The main docker compose file is `compose_local_files.yaml`
 - A python script is used to call docker compose in an easier way : `config_manager.py`
 - You can have more informations in the `README.md`
 - At maximum, you can have the following containers : 
   - `img-ann-fiftyone` : main central container
   - `img-ann-mongodb` : database for fiftyone
   - `img-ann-label-studio` : for annotations with label studio
   - `img-ann-sa2-label-studio` : for pre-annotations (using SAM 2 neural network) for label studio
  - You can run the python scripts inside the folder `PythonUtils`. These folder is bind mounted for the containers
    - The big majority of the scripts are for fifytone. Example : `docker exec -it img-ann-fiftyone python3 /home/PythonUtils/export_fiftyone_dataset.py $FIFTYONE_DATASET_NAME -e /home/local_images/exports/$FIFTYONE_DATASET_NAME`
    - Some are for label studio (e.g. `brush_polygon_convertion.py`)