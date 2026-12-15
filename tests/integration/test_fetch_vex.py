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

"""Integration test for the csspin_tooling.fetch_vex task."""

from __future__ import annotations

import json
from pathlib import Path as PathlibPath

import pytest
from pytest_httpserver import HTTPServer

from .helpers import execute_spin


@pytest.mark.integration
def test_fetch_vex_writes_empty_vex_for_unknown_project(
    httpserver: HTTPServer, tmp_path: PathlibPath
) -> None:
    """A project that Dependency-Track answers with 404 gets an empty VEX file.

    The file name is the lowercase project name with special characters replaced.
    """
    httpserver.expect_request("/api/v1/project/lookup").respond_with_data(status=404)
    target = tmp_path / "vex"

    execute_spin(
        yaml="fetch_vex.yaml",
        env=tmp_path,
        cmd=(
            f"-p fetch_vex.deptrack_url=http://{httpserver.host}:{httpserver.port} "
            "-p fetch_vex.deptrack_api_key=secret "
            "-p fetch_vex.project_name=cs.Foo "
            f"-p fetch_vex.target_directory={target.as_posix()} "
            "fetch-vex 2026.2.0"
        ),
    )

    vex = json.loads((target / "cs_foo.vex.json").read_text())
    assert vex["bomFormat"] == "CycloneDX"
    assert vex["metadata"]["component"]["name"] == "cs.Foo"
    assert "vulnerabilities" not in vex
    tool = vex["metadata"]["tools"]["components"][0]
    assert tool["name"] == "csspin-tooling"
    assert tool["version"]
