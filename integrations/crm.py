"""CRM integration layer for Salesforce, HubSpot, and generic webhooks."""
import sys, os, json, time, csv, io
import requests
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection, get_facilities

SALESFORCE_MAPPING = {
    "facility_name": "Name", "phone_primary": "Phone", "website_url": "Website",
    "address_1": "BillingStreet", "city": "BillingCity", "state": "BillingState",
    "zip": "BillingPostalCode", "facility_type": "Type", "specialties": "Description",
}
HUBSPOT_MAPPING = {
    "facility_name": "name", "phone_primary": "phone", "website_url": "website",
    "address_1": "address", "city": "city", "state": "state",
    "zip": "zip", "facility_type": "industry",
}

class CRMConfig:
    def __init__(self, crm_type, api_key=None, api_url=None, field_mapping=None,
                 webhook_url=None, batch_size=100, dry_run=False):
        self.crm_type = crm_type
        self.api_key = api_key or os.getenv(f"{crm_type.upper()}_API_KEY", "")
        self.api_url = api_url
        self.field_mapping = field_mapping or self._default_mapping()
        self.webhook_url = webhook_url
        self.batch_size = batch_size
        self.dry_run = dry_run

    def _default_mapping(self):
        if self.crm_type == "salesforce":
            return SALESFORCE_MAPPING
        elif self.crm_type == "hubspot":
            return HUBSPOT_MAPPING
        return {k: k for k in ["facility_name", "phone_primary", "website_url", "city", "state"]}

def map_facility_to_crm(facility, field_mapping):
    mapped = {}
    for src, dst in field_mapping.items():
        val = facility.get(src)
        if val is not None:
            mapped[dst] = str(val)
    return mapped

def push_to_salesforce(facilities, config):
    stats = {"total": len(facilities), "pushed": 0, "failed": 0, "errors": []}
    if config.dry_run:
        print(f"[CRM:SF] DRY RUN: would push {len(facilities)} records")
        stats["pushed"] = len(facilities)
        return stats
    for fac in facilities:
        mapped = map_facility_to_crm(fac, config.field_mapping)
        try:
            resp = requests.post(f"{config.api_url}/services/data/v58.0/sobjects/Account",
                                 json=mapped, headers={"Authorization": f"Bearer {config.api_key}",
                                                       "Content-Type": "application/json"}, timeout=30)
            if resp.status_code in (200, 201):
                stats["pushed"] += 1
            else:
                stats["failed"] += 1
                stats["errors"].append(f"{resp.status_code}: {resp.text[:100]}")
        except Exception as e:
            stats["failed"] += 1
            stats["errors"].append(str(e)[:100])
    return stats

def push_to_hubspot(facilities, config):
    stats = {"total": len(facilities), "pushed": 0, "failed": 0, "errors": []}
    if config.dry_run:
        print(f"[CRM:HS] DRY RUN: would push {len(facilities)} records")
        stats["pushed"] = len(facilities)
        return stats
    url = "https://api.hubapi.com/crm/v3/objects/companies"
    for fac in facilities:
        mapped = map_facility_to_crm(fac, config.field_mapping)
        try:
            resp = requests.post(url, json={"properties": mapped},
                                 headers={"Authorization": f"Bearer {config.api_key}"}, timeout=30)
            if resp.status_code in (200, 201):
                stats["pushed"] += 1
            else:
                stats["failed"] += 1
                stats["errors"].append(f"{resp.status_code}: {resp.text[:100]}")
        except Exception as e:
            stats["failed"] += 1
            stats["errors"].append(str(e)[:100])
        time.sleep(0.2)
    return stats

def push_to_webhook(facilities, config):
    stats = {"total": len(facilities), "pushed": 0, "failed": 0, "errors": []}
    if config.dry_run:
        print(f"[CRM:WH] DRY RUN: would push {len(facilities)} to {config.webhook_url}")
        stats["pushed"] = len(facilities)
        return stats
    for i in range(0, len(facilities), config.batch_size):
        batch = facilities[i:i + config.batch_size]
        payload = [map_facility_to_crm(f, config.field_mapping) for f in batch]
        try:
            resp = requests.post(config.webhook_url, json=payload, timeout=30)
            if resp.status_code < 400:
                stats["pushed"] += len(batch)
            else:
                stats["failed"] += len(batch)
        except Exception as e:
            stats["failed"] += len(batch)
            stats["errors"].append(str(e)[:100])
    return stats

def export_crm_csv(facilities, config):
    os.makedirs(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports"), exist_ok=True)
    filepath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports", f"crm_{config.crm_type}_export.csv")
    mapped = [map_facility_to_crm(f, config.field_mapping) for f in facilities]
    if not mapped:
        return filepath
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=mapped[0].keys())
        writer.writeheader()
        writer.writerows(mapped)
    print(f"[CRM] Exported {len(mapped)} records to {filepath}")
    return filepath

def sync_to_crm(crm_type, filters=None, config_overrides=None):
    config = CRMConfig(crm_type, **(config_overrides or {}))
    facilities = get_facilities(filters=filters, limit=config.batch_size)
    print(f"[CRM] Syncing {len(facilities)} facilities to {crm_type}")
    if crm_type == "salesforce":
        return push_to_salesforce(facilities, config)
    elif crm_type == "hubspot":
        return push_to_hubspot(facilities, config)
    elif crm_type == "webhook":
        return push_to_webhook(facilities, config)
    elif crm_type == "csv":
        path = export_crm_csv(facilities, config)
        return {"filepath": path, "total": len(facilities)}
    return {"error": f"Unknown CRM type: {crm_type}"}

if __name__ == "__main__":
    config = CRMConfig("csv", dry_run=True)
    fac = {"facility_name": "Test Hospital", "phone_primary": "555-1234", "website_url": "https://test.com",
           "city": "Dallas", "state": "TX", "zip": "75001"}
    mapped = map_facility_to_crm(fac, SALESFORCE_MAPPING)
    print(f"Salesforce mapped: {mapped}")
    mapped = map_facility_to_crm(fac, HUBSPOT_MAPPING)
    print(f"HubSpot mapped: {mapped}")
