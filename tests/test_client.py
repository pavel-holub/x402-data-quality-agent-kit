import copy
import unittest

from x402_agent_kit.client import (ClientError, NETWORK, RECIPIENT, USDC, ORIGIN,
    Reply, encode, plan_order, prepare_payment, recover, verify_quote)


class Wallet:
    address = "0x" + "12"*20

    def transfer_signature(self, auth):
        raise AssertionError("Approval must be required before signing")


class Tests(unittest.TestCase):
    def setUp(self):
        self.plan = plan_order("json-quality", {"document_base64":"e30=","schema":{}}, 10000)
        self.quote = {"x402Version":2, "resource":{"url":ORIGIN+"/v1/json-quality"},
                      "accepts":[{"scheme":"exact","network":NETWORK,"payTo":RECIPIENT,"asset":USDC,
                                  "amount":"10000","maxTimeoutSeconds":600,
                                  "extra":{"name":"USD Coin","version":"2","assetTransferMethod":"eip3009"}}]}

    def reply(self, quote):
        return Reply(402, {"payment-required":encode(quote)}, quote)

    def test_pins_budget_network_and_merchant_before_wallet(self):
        with self.assertRaises(ClientError):
            plan_order("json-quality", {},9999)
        for key,value in (("payTo", "0x"+"33"*20), ("amount","10001"), ("network","eip155:1")):
            quote = copy.deepcopy(self.quote)
            quote["accepts"][0][key] = value
            with self.assertRaises(ClientError):
                verify_quote(self.plan,self.reply(quote))

    def test_declined_approval_never_signs_or_sends_payment(self):
        seen=[]
        def send(method,url,headers):
            self.assertNotIn("PAYMENT-SIGNATURE",headers)
            seen.append(method)
            return self.reply(self.quote)
        with self.assertRaises(ClientError):
            prepare_payment(self.plan,Wallet(),lambda x:False,lambda x:self.fail(),send)
        self.assertEqual(seen,["GET"])

    def test_recovery_never_contains_payment_signature(self):
        self.plan["payment"] = {"payload":{"authorization":{"from": Wallet.address}}}
        def send(method,url,headers):
            self.assertEqual(method,"GET")
            self.assertEqual(list(headers),["Idempotency-Key"])
            return Reply(202,{"retry-after":"30"},{})
        result = recover(self.plan,send=send)
        self.assertEqual(result,{"status":202,"retry_after":"30"})
