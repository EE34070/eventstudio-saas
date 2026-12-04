"""Attribue (ou retire) le rôle d'éditeur de la console plateforme à un compte existant.

    cd backend
    MONGO_URL="<cluster>" CONTROL_DB=platform python -m scripts_saas.grant_platform_admin florian@exemple.fr
    MONGO_URL="<cluster>" CONTROL_DB=platform python -m scripts_saas.grant_platform_admin florian@exemple.fr --revoke
    MONGO_URL="<cluster>" CONTROL_DB=platform python -m scripts_saas.grant_platform_admin --lock "Exclusivity Events" "Le Frenchie"

Le compte doit s'être connecté au moins une fois (fiche dans platform.users). Le rôle n'est jamais attribuable par l'API.
`--lock` verrouille des sociétés par nom : leur configuration reste en lecture seule dans la console.
"""
import argparse
import asyncio
import os
import re
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorClient


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("emails", nargs="*")
    ap.add_argument("--revoke", action="store_true")
    ap.add_argument("--lock", nargs="*", default=[], help="noms de sociétés à verrouiller")
    a = ap.parse_args()
    ctl = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ.get("CONTROL_DB", "platform")]
    now = datetime.now(timezone.utc).isoformat()
    for e in a.emails:
        u = await ctl.users.find_one({"email": e.strip().lower()}, {"_id": 0, "user_id": 1, "name": 1})
        if not u:
            print(f"Compte introuvable (connectez-vous d'abord une fois) : {e}")
            continue
        if a.revoke:
            await ctl.users.update_one({"user_id": u["user_id"]}, {"$unset": {"platform_role": "", "support_org_id": ""}})
        else:
            await ctl.users.update_one({"user_id": u["user_id"]}, {"$set": {"platform_role": "admin"}})
        await ctl.platform_audit.insert_one({"at": now, "actor": "script", "action": "platform_role_revoke" if a.revoke else "platform_role_grant", "target": e})
        print(("Rôle retiré : " if a.revoke else "Éditeur : ") + e)
    for name in a.lock:
        r = await ctl.orgs.update_many({"name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}, {"$set": {"platform_locked": True}})
        await ctl.platform_audit.insert_one({"at": now, "actor": "script", "action": "org_lock", "target": name})
        print(f"Verrouillée : {name} ({r.modified_count})")


if __name__ == "__main__":
    asyncio.run(main())
