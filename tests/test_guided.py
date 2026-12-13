import copy
import unittest
from unittest.mock import patch, Mock
from x402_agent_kit.client import Reply, ClientError, NETWORK, encode, units
from x402_agent_kit.guided import checkout, delay
import test_client
from test_client import Wallet


class Guided(unittest.TestCase):
    def setUp(self):
        fixture=test_client.Tests()
        fixture.setUp()
        self.plan=fixture.plan
        self.quote=fixture.reply(fixture.quote)
        self.wallet=Mock(address=Wallet.address)
        self.wallet.transfer_signature.return_value="0x"+"ab"*65
        self.approve=Mock(return_value=True)
        self.saved=[]
        self.ok=Reply(200,{"payment-response":encode(dict(network=NETWORK,payer=Wallet.address,
                      transaction="0x"+"12"*32,success=True))},dict(order_id="ab"*16,result={"status":"pass"}))

    def run_case(self,send,resume=False):
        return checkout(self.plan,self.wallet,self.approve,lambda p:self.saved.append(copy.deepcopy(p)),resume=resume,send=send)

    def test_recover_only(self):
        for status in (202,504,429,503,None):
            self.setUp()
            def call(method,url,headers,body=None):
                if method=="POST":
                    self.assertIn("payment",self.saved[-1])
                    if status is None:
                        raise TimeoutError()
                    return Reply(status,{"retry-after":"1"},{})
                if not headers:
                    return self.quote
                self.assertEqual(headers,{"Idempotency-Key":self.plan["key"]})
                return self.ok
            with patch("x402_agent_kit.guided.time.sleep"),patch("x402_agent_kit.guided.time.time",side_effect=[1,1,1,1,1,4,4]):
                result=self.run_case(call)
            self.assertEqual(result["status"],200)
            self.wallet.transfer_signature.assert_called_once()
            self.assertEqual(self.approve.call_args.args[0]["amount_usdc"],"0.01")

    def test_interruption_restart(self):
        with self.assertRaises(KeyboardInterrupt):
            self.run_case(Mock(side_effect=[self.quote, KeyboardInterrupt()]))
        self.plan=self.saved[0]
        send=Mock(return_value=self.ok)
        self.assertEqual(self.run_case(send,True)["status"],200)
        self.assertEqual(send.call_args.args[0],"GET")
        with self.assertRaises(ClientError):
            self.run_case(send)
        self.wallet.transfer_signature.assert_called_once()

    def test_long_retry_survives_restart(self):
        send=Mock(side_effect=[self.quote,Reply(429,{"retry-after":"3600"},{})])
        self.assertGreater(self.run_case(send)["retry_after_seconds"],3500)
        self.plan=self.saved[-1]
        self.assertEqual(self.run_case(send,True)["status"],429)
        self.assertEqual(send.call_count,2)

    def test_untrusted_failure(self):
        send=Mock(side_effect=[self.quote,Reply(504,{"retry-after":"LEAK"},{"error":"LEAK"})])
        self.assertNotIn("LEAK",str(self.run_case(send)))
        with self.assertRaises(ClientError):
            self.run_case(send,True)
        self.assertEqual(delay("0"),1)
        self.assertGreater(delay("Sat, 01 Jan 2050 00:00:00 GMT"),60)
        self.assertEqual(units(1000001),"1.000001")

    def test_wrong_receipt(self):
        self.ok.headers["payment-response"]=encode({"success":True})
        with self.assertRaises(ClientError):
            self.run_case(Mock(side_effect=[self.quote,self.ok]))

class CLIRecovery(unittest.TestCase):
    def test_interrupted_disk_order_and_restart(self):
        import contextlib, io, json, tempfile
        from pathlib import Path
        from x402_agent_kit.cli import main
        scenario=Guided()
        scenario.setUp()
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/"order with spaces"
            source=Path(d)/"request.json"
            source.write_text('{"schema":{},"document_base64":"e30="}')
            out,err=io.StringIO(),io.StringIO()
            args=["cli","buy","json-quality",str(source),str(folder),"--budget-usdc","0.01","--keystore","local"]
            def run(args,send):
                with patch("sys.argv",args),patch("x402_agent_kit.cli.LocalWallet",return_value=scenario.wallet), \
                     patch("x402_agent_kit.cli.confirm",return_value=True), \
                     patch("x402_agent_kit.cli.checkout",side_effect=lambda *a,**k: checkout(*a,send=send,**k)), \
                     contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                    main()
            with self.assertRaises(SystemExit):
                run(args,Mock(side_effect=[scenario.quote,KeyboardInterrupt()]))
            self.assertIn("x402-data-quality resume ",err.getvalue())
            state=json.loads((folder/"order.json").read_text())
            self.assertNotIn(state["key"],err.getvalue())
            self.assertNotIn(state["payment"]["payload"]["signature"],err.getvalue())
            self.assertEqual((folder/"order.json").stat().st_mode & 0o777,0o600)
            with self.assertRaises(SystemExit):
                run(args,Mock(side_effect=AssertionError))
            send=Mock(return_value=scenario.ok)
            run(["cli","resume",str(folder)],send)
            self.assertEqual(send.call_args.args[0],"GET")
            self.assertEqual(json.loads(out.getvalue())["status"],200)
            scenario.wallet.transfer_signature.assert_called_once()
