# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 CONTACT Software GmbH
# https://www.contact-software.com/
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Fetches the VEX file for a given project from Dependency-Track."""

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata

import requests
from click import STRING
from csspin import argument, config, die, info, mkdir, task, warn, writetext
from csspin.tree import ConfigTree
from path import Path

# -- Spin task -----------------------------------------------------------------
defaults = config(
    project_name="{spin.project_name}",
    target_directory="{spin.project_root}",
    cyclonedx_version="1.6",
)


@task()
def fetch_vex(
    cfg: ConfigTree,
    project_version: argument(type=STRING, required=True),  # type: ignore[valid-type]
) -> None:
    """Automated VEX file download for Dependency-Track.

    Fetches the VEX data for the configured project from the configured
    Dependency-Track instance and stores it as a JSON located in the configured
    target directory."""

    # input validation
    required_inputs = (
        (cfg.fetch_vex.deptrack_url, "fetch_vex.deptrack_url"),
        (cfg.fetch_vex.deptrack_api_key, "fetch_vex.deptrack_api_key"),
        (cfg.fetch_vex.project_name, "fetch_vex.project_name"),
    )
    for value, desc in required_inputs:
        if not value:
            die(f"Required configuration value {desc} missing")

    target_project = Project(cfg.fetch_vex.project_name, project_version)
    deptrack = DepTrackAPI(
        cfg.fetch_vex.deptrack_url,
        cfg.fetch_vex.deptrack_api_key,
        cfg.fetch_vex.cyclonedx_version,
    )
    _write_vex(
        deptrack.get_vex(target_project),
        cfg.fetch_vex.target_directory,
        cfg.fetch_vex.project_name,
    )


# -- DepTrack API --------------------------------------------------------------
@dataclass
class Project:
    """Minimal representation of a Project as defined by Dependency-Track"""

    name: str
    version: str
    uuid: str | None = None


@dataclass
class DepTrackAPI:
    """Helper class to retrieve VEX data from Dependency-Track"""

    url: str
    api_key: str
    cyclonedx_version: str

    def get_uuid(self, project: Project) -> str | None:
        """Retrieves a project's UUID from DepTrack.

        Returns None if DepTrack does not know the project (HTTP 404). Every
        other failure stops spin."""
        response = requests.get(
            f"{self.url}/api/v1/project/lookup",
            params={"name": project.name, "version": project.version},
            headers={"X-API-Key": self.api_key},
            timeout=10,
        )

        if response.status_code == 404:
            # Missing project will get an empty vex
            return None

        if not response.ok:
            die(f"Unable to get project UUID: ({response.status_code}) {response.text}")

        return response.json()["uuid"]  # type: ignore

    def get_vex(self, project: Project) -> dict:
        """Retrieves the project's VEX data as a dict.

        A project that DepTrack does not know yet has no vulnerabilities, so
        an empty VEX document is returned for it."""
        project.uuid = self.get_uuid(project)
        if project.uuid is None:
            # A mistyped project name looks the same, so keep the message visible.
            warn(
                f"Project {project.name} {project.version} not found at {self.url}. "
                "Writing an empty VEX file. Check fetch_vex.project_name if this "
                "project is not new."
            )
            return _empty_vex(project, self.cyclonedx_version)
        info(
            f"Retrieved project UUID {project.uuid} "
            f"({project.name} {project.version}) from {self.url}"
        )
        response = requests.get(
            f"{self.url}/api/v1/vex/cyclonedx/project/{project.uuid}",
            params={"version": self.cyclonedx_version},
            headers={"X-API-Key": self.api_key},
            timeout=10,
        )

        if not response.ok:
            die(
                f"Unable to get VEX file from DepTrack: ({response.status_code}) {response.text}",
            )

        return response.json()  # type: ignore


# -- Internals -----------------------------------------------------------------
def _empty_vex(project: Project, cyclonedx_version: str) -> dict:
    """Builds a minimal valid CycloneDX document without vulnerabilities."""
    return {
        "bomFormat": "CycloneDX",
        "specVersion": cyclonedx_version,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "supplier": {"name": "CONTACT Software"},
                        "name": "csspin-tooling",
                        "version": metadata.version("csspin-tooling"),
                    }
                ]
            },
            "component": {
                "type": "application",
                "name": project.name,
                "version": project.version,
            },
        },
    }


def _write_vex(vex_data: dict, target_dir: Path, project_name: str) -> None:
    """Serializes the VEX data to JSON and writes it to the given target directory.

    The file name is the lowercase project name with special characters replaced
    by an underscore. setuptools-ce looks for this name when it adds the VEX
    file to the wheel."""
    path = target_dir / (
        re.sub(r"[^+\-a-z0-9]+", "_", project_name.lower()) + ".vex.json"
    )
    info(f"Writing VEX data to {path}")

    mkdir(str(target_dir))
    writetext(path, json.dumps(vex_data))
