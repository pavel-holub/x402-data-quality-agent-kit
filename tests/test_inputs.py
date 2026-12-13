import base64
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from x402_agent_kit.cli import main
from x402_agent_kit.inputs import json_envelope, usdc_atoms
from x402_agent_kit.client import ClientError


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw, self.schema = self.root / "input", self.root / "schema"
        self.schema.write_bytes(b'{"type":"object"}')
        self.raw.write_bytes(b' {"a":{"x":1,"x":2}}\r\n')

    def test_exact(self):
        for price, atoms in [("0.01",10000),("0.030000",30000),("0.05",50000),("0.000001",1),("999999999999.999999",999999999999999999)]:
            self.assertEqual(usdc_atoms(price),atoms)
        for bad in ("1e-2","-1","0.0100001","NaN","0,01","01"," 1",0.01):
            with self.assertRaises(ClientError):
                usdc_atoms(bad)

    def test_limits(self):
        for raw in (b"",b"0"*32769,b"\xff"):
            self.raw.write_bytes(raw)
            with self.assertRaises(ClientError):
                json_envelope(self.raw,self.schema)
        self.raw.write_bytes(b"0")
        for schema in (b"[]",b"null",b"{" ,b'{"x":1,"x":2}',b" "*8193):
            self.schema.write_bytes(schema)
            with self.assertRaises(ClientError):
                json_envelope(self.raw,self.schema)

    def invoke(self, *args):
        output = io.StringIO()
        with patch("sys.argv",["cli","plan","json-quality",str(self.raw),str(self.root/"order"),*args]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            main()
        self.assertNotIn("document_base64",output.getvalue())
        p = self.root/"order"/"order.json"
        self.assertEqual(p.stat().st_mode & 0o077,0)
        return json.loads(p.read_bytes())

    def test_original_bytes(self):
        order = self.invoke("--budget-usdc","0.01","--schema",str(self.schema),"--mode","siwx")
        self.assertEqual(base64.b64decode(order["body"]["document_base64"]),self.raw.read_bytes())
        self.assertEqual(order["budget"],10000)
        self.assertEqual(order["mode"],"siwx")

    def test_old_interface(self):
        self.raw.write_bytes(b'{"document_base64":"e30=","schema":true}')
        self.assertEqual(self.invoke("--budget-atoms","10000")["mode"],"key")

    def test_budget_guards(self):
        for opts in ([],["--budget-usdc","0.009999"],["--budget-usdc","0.01","--budget-atoms","10000"]):
            with self.assertRaises(SystemExit):
                self.invoke("--schema",str(self.schema),*opts)
            self.assertFalse((self.root/"order"/"order.json").exists())
