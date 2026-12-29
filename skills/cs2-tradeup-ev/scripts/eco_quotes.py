"""Query one ECOSteam listing market. Only the read-only SellGoodsList endpoint is used."""

import argparse
import base64
import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

URL = "https://openapi.ecosteam.cn/Api/Market/SellGoodsList"


def canonical(params):
    keys = sorted(params, key=lambda key: (key.lower(), key))
    return "&".join(f"{k}={params[k]}" for k in keys if k != "Sign" and params[k] not in (None, ""))


def make_client(partner=None, key_data=None):
    """Use the CLI environment or explicit in-memory credentials supplied by the desktop UI."""
    import requests
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    if partner is None and key_data is None:
        partner = os.environ["ECO_PARTNER_ID"]
        key_data = Path(os.environ["ECO_KEY_FILE"]).read_bytes()
    if not partner or not key_data:
        raise ValueError("Supply both partner ID and RSA key")
    partner = partner.strip()
    if b"-----BEGIN" in key_data:
        key = serialization.load_pem_private_key(key_data.strip(), None)
    else:
        key = serialization.load_der_private_key(
            base64.b64decode(b"".join(key_data.split()), validate=True), None
        )
    if not partner or not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("Check ECO account settings")

    def get_page(params):
        body = dict(params, PartnerId=partner, Timestamp=str(int(time.time())))
        signature = key.sign(canonical(body).encode(), padding.PKCS1v15(), hashes.SHA256())
        body["Sign"] = base64.b64encode(signature).decode("ascii")
        try:
            response = requests.post(
                URL, json=body, headers={"language": "2"}, timeout=(5, 25), allow_redirects=False
            )
            if response.status_code != 200:
                raise RuntimeError(f"ECO returned HTTP {response.status_code}")
            data = response.json(parse_float=Decimal)
        except requests.RequestException as exc:
            raise RuntimeError(f"ECO connection failed ({type(exc).__name__})") from None
        if str(data.get("ResultCode")) != "0":
            raise RuntimeError("ECO rejected the request. Check permissions and rate limits")
        return data["ResultData"]

    return get_page


def lookup(fetch, name, low, high, max_pages=10, *, include_ids=False):
    plain = low is None and high is None
    if not name.strip() or (
        not plain
        and (
            low is None
            or high is None
            or not low.is_finite()
            or not high.is_finite()
            or not 0 <= low < high <= 1
        )
    ):
        raise ValueError("Use an exact market name and 0 <= low < high <= 1")
    if not 1 <= max_pages <= 50:
        raise ValueError("Choose 1 to 50 pages")
    params = dict(GameId="730", HashName=name, PageSize=100, GoodRange=1)
    if not plain:
        params["EndPaintWear"] = float(high)
    if low:
        params["StartPaintWear"] = float(low)
    seen, offers = set(), {}
    total = None
    for page in range(1, max_pages + 1):
        if page > 1:
            time.sleep(0.35)
        result = fetch(dict(params, PageIndex=page))
        count = int(result["TotalRecord"])
        if count < 0 or (total is not None and total != count):
            raise RuntimeError("Listing count changed. Retry the query")
        total = count
        batch = result["PageResult"] or []
        for row in batch:
            listing = str(row.get("GoodsNum") or "")
            if not listing or listing in seen:
                raise RuntimeError("Missing or repeated listing identifier. Retry the query")
            seen.add(listing)
            if row["HashName"] != name:
                continue
            wear = None if plain else Decimal(str(row["PaintWear"]))
            price = Decimal(str(row["SellingPrice"]))
            if (not plain and not wear.is_finite()) or not price.is_finite() or price <= 0:
                raise RuntimeError("Invalid ECO quote")
            if not plain and not (low <= wear < high or wear == high == 1):
                continue
            asset = str(row.get("AssetId") or "0")
            identity = ("listing", listing) if asset == "0" else ("asset", asset)
            if identity not in offers or price < offers[identity]["price"]:
                offers[identity] = dict(wear=wear, price=price, paint_index=row.get("PaintIndex"))
                if include_ids:
                    offers[identity].update(asset_id=asset, listing_id=listing)
        if len(seen) == total:
            break
        if not batch or len(seen) > total:
            raise RuntimeError("Incomplete or inconsistent page")
    else:
        raise RuntimeError("Page limit reached. Narrow the interval or raise --max-pages")
    ordered = sorted(offers.values(), key=lambda row: (row["price"], row["wear"]))
    return dict(
        market=name,
        as_of_utc=datetime.now(timezone.utc).isoformat(),
        low=low,
        high=high,
        pages=page,
        matched=len(ordered),
        offers=ordered,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="Exact market hash name including exterior")
    parser.add_argument("low")
    parser.add_argument("high")
    parser.add_argument("--max-pages", type=int, default=10)
    args = parser.parse_args()
    try:
        results = lookup(make_client(), args.name, Decimal(args.low), Decimal(args.high), args.max_pages)
        print(json.dumps(results, default=str, ensure_ascii=False, indent=2))
    except RuntimeError as exc:
        parser.error(str(exc))
    except ImportError:
        parser.error("Install the optional requests and cryptography packages")
    except (KeyError, TypeError, OSError, InvalidOperation, ValueError, AttributeError):
        parser.error("Check arguments, ECO_PARTNER_ID, ECO_KEY_FILE and the ECO response format")
