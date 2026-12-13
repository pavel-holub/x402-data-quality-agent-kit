"""Interactive customer approval and private storage for a single order."""
import argparse
import fcntl
import json
import os
import re
import stat
import shlex
from http.client import HTTPException
from .guided import amounts, checkout
import sys
import tempfile
import time
from contextlib import contextmanager
from getpass import getpass
from pathlib import Path

from .inputs import json_envelope, usdc_atoms
from .client import (ClientError, PRICES, RECIPIENT, USDC, NETWORK, get_quote, plan_order,
                     prepare_payment, read_json, recover, submit)


class LocalWallet:
    def __init__(self, path):
        from eth_account import Account
        self.api = Account
        self.keystore = read_file(path, 256000)
        self.address = "0x"+self.keystore.get("address", "").removeprefix("0x")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", self.address):
            raise ClientError("Encrypted V3 keystore must contain the account address")
        self.account = None

    def unlock(self):
        if self.account is None:
            try:
                with open("/dev/tty","w") as tty:
                    password = getpass("Unlock customer wallet locally: ", stream=tty)
                self.account = self.api.from_key(self.api.decrypt(self.keystore, password))
            except (OSError, ValueError, KeyError):
                raise ClientError("Unable to unlock the local wallet") from None
            if self.account.address.lower() != self.address.lower():
                raise ClientError("Keystore address does not match decrypted account")
        return self.account

    def transfer_signature(self, auth):
        fields = {"from":"address","to":"address","value":"uint256","validAfter":"uint256",
                  "validBefore":"uint256","nonce":"bytes32"}
        signed = self.unlock().sign_typed_data(
            domain_data={"name":"USD Coin","version":"2","chainId":8453,"verifyingContract":USDC},
            message_types={"TransferWithAuthorization":[{"name":k,"type":v} for k,v in fields.items()]},
            message_data={**auth, **{k:int(auth[k]) for k in ("value","validAfter","validBefore")},
                          "nonce":bytes.fromhex(auth["nonce"][2:])})
        return "0x"+bytes(signed.signature).hex()

    def identity_signature(self, message):
        from eth_account.messages import encode_defunct
        return "0x"+bytes(self.unlock().sign_message(encode_defunct(text=message)).signature).hex()


def read_file(path, limit):
    with open(path,"rb") as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ClientError("Local file exceeds the size limit")
    result = read_json(raw)
    if not isinstance(result, dict):
        raise ClientError("Expected a JSON object")
    return result


@contextmanager
def locked_order(folder):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    metadata = folder.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
        raise ClientError("Order folder must be a private directory you own (mode 0700)")
    with os.fdopen(os.open(folder/"lock",os.O_NOFOLLOW|os.O_CREAT|os.O_RDWR,0o600),"r+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path = folder/"order.json"

        def save(order):
            with tempfile.NamedTemporaryFile(mode="w",dir=folder,delete=False) as pending:
                temp = Path(pending.name)
                try:
                    json.dump(order,pending,allow_nan=False)
                    pending.flush()
                    os.fsync(pending.fileno())
                    pending.close()
                    temp.replace(path)
                    fd = os.open(folder,os.O_RDONLY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                finally:
                    temp.unlink(missing_ok=True)
        yield path,save


def confirm(details, prompt="PAY"):
    try:
        # Approval is intentionally unavailable over stdin, environment variables, or MCP.
        with open("/dev/tty","w") as tty:
            tty.write("\n"+json.dumps(details,indent=2)+f"\nType {prompt} to approve, or press Enter: ")
            tty.flush()
            with open("/dev/tty", "r") as keyboard:
                return keyboard.readline().strip() == prompt
    except OSError:
        raise ClientError("Customer approval requires an interactive terminal") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    for action in ("plan","quote","pay","recover","resend","resume","buy"):
        command = sub.add_parser(action)
        if action not in ("plan","buy"):
            command.add_argument("order_dir",type=Path)
        if action in ("pay","recover","resend","resume","buy"):
            command.add_argument("--keystore",type=Path,required=action=="buy")
        if action in ("plan","buy"):
            command.add_argument("service",choices=PRICES)
            command.add_argument("body",type=Path)
            command.add_argument("order_dir",type=Path)
            budget = command.add_mutually_exclusive_group(required=True)
            budget.add_argument("--budget-atoms", type=int)
            budget.add_argument("--budget-usdc", help="Exact decimal USDC, e.g. 0.01")
            command.add_argument("--schema", type=Path, help="For json-quality use original UTF-8 bytes plus this schema file")
            command.add_argument("--mode",choices=("key","siwx"),default="key")
    args = parser.parse_args()
    hint = None
    try:
        with locked_order(args.order_dir) as (path,save):
            action = args.action
            if action in ("plan","buy"):
                if path.exists():
                    raise ClientError("Order already exists")
                if args.schema and args.service != "json-quality":
                    raise ClientError("--schema requires json-quality")
                cap = usdc_atoms(args.budget_usdc) if args.budget_usdc is not None else args.budget_atoms
                body = json_envelope(args.body, args.schema) if args.schema else read_file(args.body, 65536)
                order = plan_order(args.service, body, cap, args.mode)
                save(order)
                result = {"service":args.service,**amounts(order),"mode":args.mode}
            else:
                order = read_file(path,131072)
            if action in ("recover","resend") and (order.get("retry_blocked") or order.get("retry_at",0)>time.time()):
                raise ClientError("Recovery cooldown active. Use resume with the original order directory.")
            if action in ("buy","resume"):
                suffix = ["--keystore",str(args.keystore.absolute())] if args.keystore else []
                folder = str(args.order_dir.absolute())
                if any(not item.isprintable() for item in [folder,*suffix]):
                    raise ClientError("Use printable local paths")
                def continuation():
                    if "payment" in order:
                        return shlex.join(["x402-data-quality","resume",folder]+(suffix if order["mode"]=="siwx" else []))
                    return shlex.join(["x402-data-quality","pay",folder]+suffix)
                hint = continuation
                if (action=="buy" or order["mode"]=="siwx") and not args.keystore:
                    raise ClientError("Supply the original --keystore for this operation")
                wallet = LocalWallet(args.keystore) if args.keystore else None
                result = checkout(order,wallet,confirm,save,resume=action=="resume")
                if result["status"] != 200:
                    print(json.dumps(result))
                    print("Existing order only: "+hint(),file=sys.stderr)
                    raise SystemExit(2)
            elif action != "plan":
                if action == "quote":
                    terms, = get_quote(order)["accepts"]
                    result = {key:terms[key] for key in ("amount","network","asset","payTo")}
                    result.update(amounts(order))
                else:
                    wallet = LocalWallet(args.keystore) if args.keystore else None
                    if action == "pay":
                        if not wallet:
                            raise ClientError("Customer must provide their encrypted keystore")
                        prepare_payment(order,wallet,confirm,save)
                        result = submit(order,wallet)
                    elif action == "recover":
                        result = recover(order,wallet)
                    else:
                        prior = recover(order,wallet)
                        retryable = (404,) if order["mode"] == "key" else (403,404)
                        if prior["status"] in retryable and confirm(
                            {"service":order["service"],"same_saved_authorization":True,
                             **amounts(order),"amount_atoms":PRICES[order["service"]],"recipient":RECIPIENT,"network":NETWORK,
                             "note":"Recovery did not return an order. This sends the existing authorization only."},
                            "RESEND"):
                            result = submit(order,wallet)
                        else:
                            result = prior
        print(json.dumps(result,ensure_ascii=False))
    except (KeyboardInterrupt, HTTPException, ClientError, OSError, ImportError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        if hint:
            print("Existing order only: "+hint(),file=sys.stderr)
        error = sys.exc_info()[1]
        print(str(error) if isinstance(error,ClientError) else
              "Local operation failed. Preserve the order state. Recover before resending.",file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
