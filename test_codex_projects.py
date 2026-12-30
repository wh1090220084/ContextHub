import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import codex_projects


class ProjectCreation(unittest.TestCase):
    def test_projectless_resume_requires_verified_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            info = dict(cwd=str(folder/"temporary"),projectId=None)
            def rpc(method, **args):
                if method == "project/list":
                    return {"data":[dict(name="mdnice",id="p",roots=[dict(path=str(folder))])]}
                if method == "thread/metadata/update":
                    info["projectId"] = args["projectId"]
                return {"thread":info}
            with patch.object(codex_projects,"server",return_value=nullcontext(rpc)), patch.object(
                codex_projects,"original_folder",return_value=folder) as origin:
                self.assertEqual(codex_projects.ensure(folder,"thread")["id"],"p")
                self.assertEqual(info["projectId"],"p")
                info["projectId"]="other"
                with self.assertRaisesRegex(ValueError,"其他项目"):
                    codex_projects.ensure(folder,"thread")
                info["projectId"]=None
                origin.return_value=folder/"other"
                with self.assertRaisesRegex(ValueError,"工作目录不同"):
                    codex_projects.ensure(folder,"thread")

    def test_removed_project_key(self):
        keys, rows = [], []

        def rpc(method, **params):
            if method == "project/list":
                return {"data": rows}
            self.assertEqual(method, "project/create")
            keys.append(params["idempotencyKey"])
            if len(keys) == 1:
                raise ValueError("project/create · idempotency key refers to deleted project: old")
            rows.append(dict(id="new", name=params["name"], roots=params["roots"]))

        with tempfile.TemporaryDirectory() as folder, patch.object(
            codex_projects, "server", return_value=nullcontext(rpc)
        ):
            for _ in range(2):
                self.assertEqual(codex_projects.ensure(Path(folder))["id"], "new")
        self.assertEqual(len(keys), 2)
        self.assertNotEqual(*keys)

    def test_other_errors_do_not_retry(self):
        def rpc(method, **params):
            if method == "project/list":
                return {"data": []}
            raise ValueError("project/create · access denied")

        with patch.object(codex_projects, "server", return_value=nullcontext(rpc)):
            with self.assertRaisesRegex(ValueError, "access denied"):
                codex_projects.ensure(Path.cwd())


if __name__ == "__main__":
    unittest.main()
