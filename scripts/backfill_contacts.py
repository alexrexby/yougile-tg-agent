"""
Backfill & sanitize script:
1. Cleans up any Telegram handles incorrectly saved into contact person "address" fields in YouGile CRM.
2. Sets deal customFields {"Telegram": telegram, "telegram": telegram} for every deal on the board.
3. Creates YouGile CRM Contact Persons for any remaining unlinked deals.
"""
import asyncio
import logging
import os
import sys

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import Config
from src.yougile_client import YouGileClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("backfill")


async def backfill_and_cleanup():
    config = Config.from_env()
    client = YouGileClient(
        api_key=config.YOUGILE_API_KEY,
        base_url=config.YOUGILE_API_URL,
        project_id=config.YOUGILE_PROJECT_ID,
        board_id=config.YOUGILE_BOARD_ID,
    )

    logger.info(f"Connecting to YouGile board {client.board_id}...")
    columns = await client.get_columns()
    if not columns:
        logger.error("No columns found.")
        return

    processed = 0
    cleaned_contacts = 0
    updated_deals = 0

    # 1. Clean existing contacts where address contains telegram handle
    logger.info("Scanning existing contacts to clean address field...")
    contacts_res = await client._request("GET", "/crm/contact-persons", params={"limit": 100})
    for cp in contacts_res.get("content", []):
        cp_id = cp.get("id")
        cp_fields = cp.get("fields") or {}
        addr = cp_fields.get("address", "")
        if addr and ("telegram" in addr.lower() or addr.strip().startswith("@")):
            logger.info(f"Cleaning incorrect address for contact «{cp.get('title')}» (was: '{addr}')...")
            # Clear address
            clean_fields = dict(cp_fields)
            clean_fields["address"] = ""
            up_c = await client._request("PUT", f"/crm/contact-persons/{cp_id}", payload={"fields": clean_fields})
            if "id" in up_c:
                cleaned_contacts += 1
                logger.info(f"✅ Contact «{cp.get('title')}» ({cp_id}) address cleaned.")
            else:
                logger.error(f"❌ Failed to clean contact {cp_id}: {up_c}")

    # 2. Process tasks: attach contacts and save deal.customFields
    logger.info("Scanning board tasks to update deal customFields and links...")
    for col in columns:
        col_id = col.get("id")
        col_title = col.get("title", "")
        tasks = await client.get_tasks(col_id, limit=50)

        for t in tasks:
            t_id = t.get("id")
            full_t = await client._request("GET", f"/tasks/{t_id}")
            if "id" not in full_t:
                continue

            processed += 1
            title = full_t.get("title", "Без названия")
            card = client._parse_task_card(full_t)
            phone = card["phone"] if card["phone"] != "—" else None
            telegram = card["telegram"] if card["telegram"] != "—" else None
            position = card["position"] if card["position"] != "—" else None

            existing_c_ids = full_t.get("deal", {}).get("contactPersonIds", [])
            contact_id = existing_c_ids[0] if existing_c_ids else None

            # If no contact linked, create one (without writing telegram to address!)
            if not contact_id:
                logger.info(f"[{col_title}] Creating contact for «{title}» (Phone: {phone}, Pos: {position})...")
                contact_res = await client.create_contact_person(
                    name=title,
                    phone=phone,
                    position=position,
                    telegram=telegram,
                )
                if contact_res and "id" in contact_res:
                    contact_id = contact_res["id"]
                    logger.info(f"Created contact {contact_id} for «{title}»")

            # Update task deal with customFields {"Telegram": ...} and contactPersonIds
            deal_payload = dict(full_t.get("deal") or {})
            needs_update = False

            if contact_id and (not existing_c_ids or existing_c_ids[0] != contact_id):
                deal_payload["contactPersonIds"] = [contact_id]
                needs_update = True

            if telegram:
                current_cfields = deal_payload.get("customFields") or {}
                if current_cfields.get("Telegram") != telegram:
                    current_cfields["Telegram"] = telegram
                    current_cfields["telegram"] = telegram
                    deal_payload["customFields"] = current_cfields
                    needs_update = True

            if needs_update:
                up_res = await client.update_task(task_id=t_id, deal=deal_payload)
                if "id" in up_res:
                    updated_deals += 1
                    logger.info(f"✅ Updated deal «{title}» ({t_id}) with Telegram field: {telegram}")
                else:
                    logger.error(f"❌ Failed to update deal {t_id}: {up_res}")

    logger.info(
        f"🎉 Backfill & cleanup complete! Processed {processed} tasks, "
        f"cleaned {cleaned_contacts} contact address fields, updated {updated_deals} deals."
    )


if __name__ == "__main__":
    asyncio.run(backfill_and_cleanup())
