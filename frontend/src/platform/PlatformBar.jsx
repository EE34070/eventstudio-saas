import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Shield } from "lucide-react";
import { toast } from "sonner";
import { useMe } from "@/context/MeContext";
import { api, errMsg } from "@/lib/api";

/* Éditeur du logiciel : sélecteur de société (accès support) et lien vers la console plateforme. */
export async function switchOrg(orgId, homeId) {
  try {
    if (!orgId || orgId === homeId) await api.post("/platform/support/exit");
    else await api.post("/platform/support/enter", { org_id: orgId });
    window.location.href = "/dashboard";
  } catch (e) { toast.error(errMsg(e)); }
}

export function PlatformSwitcher() {
  const { me } = useMe();
  const [data, setData] = useState(null);
  const admin = !!me?.platform?.admin;
  useEffect(() => { if (admin) api.get("/platform/support/orgs").then((r) => setData(r.data)).catch(() => {}); }, [admin]);
  if (!admin) return null;
  const cur = me?.org?.id;
  return (
    <div className="mr-1 hidden items-center gap-1.5 md:flex" data-testid="platform-switcher">
      <Link to="/platform" className="icon-btn" title="Console plateforme" aria-label="Console plateforme"><Shield className="h-5 w-5" /></Link>
      {data && (
        <select className="h-9 max-w-[220px] rounded-full border border-border bg-background px-3 text-xs" value={cur || ""} onChange={(e) => switchOrg(e.target.value, data.home_org_id)} aria-label="Société">
          {data.orgs.map((o) => <option key={o.id} value={o.id}>{o.id === data.home_org_id ? "★ " : ""}{o.name}{o.is_demo ? " (démo)" : ""}</option>)}
        </select>
      )}
    </div>
  );
}

export function SupportBanner() {
  const { me } = useMe();
  if (!me?.platform?.support) return null;
  return (
    <div className="sticky top-0 z-40 flex flex-wrap items-center justify-center gap-3 bg-indigo-600 px-4 py-2 text-sm font-semibold text-white" data-testid="support-banner">
      Accès support éditeur : vous travaillez dans « {me.org?.name} »{me.platform.demo ? " (démo)" : ""} avec les droits administrateur. Vos actions sont journalisées.
      <button className="rounded-full bg-white px-3 py-1 text-xs text-indigo-700" onClick={() => switchOrg(null, me.platform.home_org_id)} data-testid="support-exit">Revenir à ma société</button>
    </div>
  );
}
