"""
Ericsson PM XML Parser (3GPP TS 32.401 / 32.435 format)
"""

import io
from datetime import datetime
from typing import Union
from lxml import etree

from normalization.vendor_mapper import vendor_mapper


class EricssomXMLParser:
    VENDOR = "ericsson"

    def parse(self, source: Union[str, bytes, io.BytesIO]) -> list[dict]:
        if isinstance(source, str):
            source = source.encode()
        if isinstance(source, bytes):
            source = io.BytesIO(source)

        tree = etree.parse(source)
        root = tree.getroot()
        records = []

        for measInfo in root.iter("{*}measInfo"):
            current_timestamp = datetime.utcnow().isoformat()
            current_counters: list[str] = []

            for child in measInfo:
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag

                if tag == "granPeriod":
                    current_timestamp = child.get("endTime", datetime.utcnow().isoformat())

                elif tag == "measTypes":
                    if child.text:
                        current_counters = child.text.strip().split()

                elif tag == "measValue":
                    if not current_counters:
                        continue
                    cell_id = child.get("measObjLdn", "UNKNOWN").split("/")[-1]

                    res_el = child.find("{*}measResults")
                    if res_el is None:
                        res_el = child.find("measResults")
                    if res_el is None or not res_el.text:
                        continue

                    raw_dict: dict = {}
                    for name, val in zip(current_counters, res_el.text.strip().split()):
                        try:
                            raw_dict[name] = float(val)
                        except (ValueError, TypeError):
                            pass

                    normalized = vendor_mapper.normalize_row(raw_dict, self.VENDOR)
                    if not normalized:
                        continue

                    records.append({
                        "cell_id": cell_id,
                        "vendor": self.VENDOR,
                        "timestamp": current_timestamp,
                        "kpis": normalized,
                        "raw": raw_dict,
                    })

        return records
