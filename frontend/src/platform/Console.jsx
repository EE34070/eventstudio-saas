import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, Building2, LogIn, Plus, ScrollText, Shapes } from "lucide-react";
import { Loading, PageHeader } from "@/components/common";
import { useMe } from "@/context/MeContext";
import { api, errMsg } from "@/lib/api";
import { L, Modal, Pill, Sel, Txt, areaCls, btn, btnGhost, card } from "@/restaurant/core";
import { switchOrg } from "./PlatformBar";

/* Console plateforme (éditeur) : sociétés, modules et options, logiciels métier, démos, journal. */

const get = (p) => api.get(p).then((r) => r.data);
const useQ = (key, path, opts = {}) => useQuery({ queryKey: ["platform", ...key], queryFn: () => get(path), ...opts });
function useM(fn, done, ok) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["platform"] }); if (ok) toast.success(ok); done?.(r); }, onError: (e) => toast.error(errMsg(e)) });
}
const ORIGIN = { plan: ["Offre", "ok"], added: ["Ajoutée", "ok"], removed: ["Retirée", "bad"], not_in_plan: ["Hors offre", "neutral"], default: ["Active", "ok"], dependency_off: ["Rubrique ou module inactif", "neutral"] };

function Guard({ children }) {
  const { me } = useMe();
  if (!me) return <Loading />;
  if (!me.platform?.admin) return <div className="text-sm text-muted-foreground">Réservé à l'éditeur du logiciel.</div>;
  return children;
}

export default function Console() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "orgs";
  const T = [["orgs", "Sociétés", Building2], ["products", "Logiciels métier", Shapes], ["journal", "Journal", ScrollText]];
  return (
    <Guard>
      <PageHeader title="Console plateforme" subtitle="Toutes les sociétés clientes, leurs modules et options, les logiciels métier et les démos." />
      <div className="mb-6 flex flex-wrap gap-1.5 border-b border-border pb-3">
        {T.map(([k, l, I]) => <button key={k} onClick={() => setSp({ tab: k })} className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm ${tab === k ? "bg-foreground text-background" : "hover:bg-accent"}`}><I className="h-4 w-4" />{l}</button>)}
      </div>
      {tab === "orgs" && <Orgs />}
      {tab === "products" && <Products />}
      {tab === "journal" && <Journal />}
    </Guard>
  );
}

function Orgs() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const { data = [], isLoading } = useQ(["orgs", q], `/platform/orgs${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  const { data: products = [] } = useQ(["products"], "/platform/products");
  const [demo, setDemo] = useState(null);
  const create = useM(() => api.post("/platform/demos", demo).then((r) => r.data), () => { window.location.href = "/dashboard"; }, "Démo créée");
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <input className="h-10 w-72 rounded-lg border border-border bg-background px-3 text-sm" placeholder="Rechercher une société" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className={btn} onClick={() => setDemo({ product_key: products[0]?.key || "", name: "" })}><Plus className="h-4 w-4" />Créer une démo</button>
      </div>
      {isLoading ? <Loading /> : (
        <div className="overflow-x-auto rounded-2xl border border-border">
          <table className="w-full text-sm">
            <thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr><th className="p-3">Société</th><th className="p-3">Logiciel métier</th><th className="p-3">Offre</th><th className="p-3">Utilisateurs</th><th className="p-3">Dernière activité</th><th className="p-3">État</th><th /></tr></thead>
            <tbody>
              {data.map((o) => (
                <tr key={o.id} className="border-t border-border hover:bg-accent/40">
                  <td className="cursor-pointer p-3" onClick={() => nav(`/platform/societes/${o.id}`)}><div className="font-medium">{o.name}</div><div className="text-xs text-muted-foreground">{(o.modules || []).join(", ") || "aucun module métier"}</div></td>
                  <td className="p-3">{o.product || <span className="text-muted-foreground">—</span>}</td>
                  <td className="p-3">{o.plan} <span className="text-xs text-muted-foreground">{o.subscription_status}</span></td>
                  <td className="p-3">{o.users}</td>
                  <td className="p-3">{(o.last_activity || "").slice(0, 10) || "—"}</td>
                  <td className="p-3 space-x-1">{o.is_demo && <Pill>Démo</Pill>}{o.locked && <Pill tone="warn">Verrouillée</Pill>}{o.status === "suspended" && <Pill tone="bad">Suspendue</Pill>}</td>
                  <td className="p-3 text-right"><button className={btnGhost} onClick={() => switchOrg(o.id, null)} title="Accès support : ouvrir l'application dans cette société"><LogIn className="h-4 w-4" />Entrer</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {demo && (
        <Modal title="Créer une société de démonstration" onClose={() => setDemo(null)}>
          <p className="mb-3 text-sm text-muted-foreground">Société vide avec les modules du logiciel choisi, exclue de la facturation. Vous y entrez directement pour voir l'application comme un client.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <L label="Logiciel métier"><Sel value={demo.product_key} onChange={(product_key) => setDemo({ ...demo, product_key })} options={products.map((p) => [p.key, p.name])} /></L>
            <L label="Nom (facultatif)"><Txt value={demo.name} onChange={(name) => setDemo({ ...demo, name })} placeholder="Démo — …" /></L>
          </div>
          <button className={`${btn} mt-4`} disabled={!demo.product_key || create.isPending} onClick={() => create.mutate()}>Créer et entrer</button>
        </Modal>
      )}
    </div>
  );
}

function Diff({ d }) {
  if (!d) return null;
  const rows = [["Rubriques activées", d.sections_on], ["Rubriques masquées", d.sections_off], ["Modules métier activés", d.modules_on], ["Modules métier retirés", d.modules_off], ["Options activées", d.features_on], ["Options masquées", d.features_off]].filter(([, v]) => v?.length);
  if (!rows.length && d.product?.from === d.product?.to) return <div className="text-sm text-muted-foreground">Aucun changement.</div>;
  return <div className="space-y-1 text-sm">{rows.map(([l, v]) => <div key={l}><b>{l}</b> : {v.join(", ")}</div>)}<p className="pt-1 text-xs text-muted-foreground">Aucune donnée n'est supprimée : un élément masqué réapparaît à la réactivation.</p></div>;
}

/** Sélecteur commun : rubriques, modules métier, options. */
function Selector({ value, set, catalog, origins }) {
  const toggle = (k, key) => set({ ...value, [k]: value[k].includes(key) ? value[k].filter((x) => x !== key) : [...value[k], key] });
  const groups = useMemo(() => catalog.features.reduce((m, f) => ({ ...m, [f.group]: [...(m[f.group] || []), f] }), {}), [catalog]);
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Rubriques</div>
        {catalog.sections.map((s) => {
          const on = value.sections.includes(s.key);
          const o = origins?.sections?.[s.key];
          return <label key={s.key} className="flex items-center justify-between gap-2 border-t border-border py-1.5 text-sm first:border-0"><span className="flex items-center gap-2"><input type="checkbox" checked={on} onChange={() => toggle("sections", s.key)} />{s.label}</span>{o && <Pill tone={ORIGIN[o]?.[1]}>{ORIGIN[o]?.[0]}</Pill>}</label>;
        })}
      </div>
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Modules métier</div>
        {catalog.modules.map((m) => <label key={m.key} className="flex items-center gap-2 border-t border-border py-1.5 text-sm first:border-0"><input type="checkbox" checked={value.modules.includes(m.key)} onChange={() => toggle("modules", m.key)} />{m.label}</label>)}
      </div>
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Options</div>
        {Object.entries(groups).map(([g, fs]) => (
          <div key={g} className="mb-2"><div className="text-xs font-medium uppercase text-muted-foreground">{g}</div>
            {fs.map((f) => {
              const req = f.requires ? f.requires.split(":") : null;
              const dep = !req || (req[0] === "section" ? value.sections.includes(req[1]) : value.modules.includes(req[1]));
              return <label key={f.key} className={`flex items-start gap-2 border-t border-border py-1.5 text-sm first:border-0 ${dep ? "" : "opacity-50"}`}><input type="checkbox" disabled={!dep} checked={dep && !value.removed.includes(f.key)} onChange={() => toggle("removed", f.key)} /><span>{f.label}{!dep && <span className="block text-xs">nécessite {req[0] === "section" ? catalog.sections.find((s) => s.key === req[1])?.label : `le module ${req[1]}`}</span>}</span></label>;
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

export function OrgPage() {
  const { id } = useParams();
  const { data: d, isLoading } = useQ(["org", id], `/platform/orgs/${id}`);
  const { data: catalog } = useQ(["catalog"], "/platform/catalog");
  const [v, setV] = useState(null);
  const [prev, setPrev] = useState(null);
  const [pick, setPick] = useState(null);
  useEffect(() => { if (d) setV({ sections: d.sections.filter((s) => s.active).map((s) => s.key), modules: d.org.modules || [], removed: d.org.feature_overrides?.removed || [] }); }, [d]);
  const planSecs = useMemo(() => new Set(d ? d.sections.filter((s) => ["plan", "removed"].includes(s.origin)).map((s) => s.key) : []), [d]);
  const body = (confirm) => ({ modules: v.modules, sections_added: v.sections.filter((s) => !planSecs.has(s)), sections_removed: [...planSecs].filter((s) => !v.sections.includes(s)), features_removed: v.removed, confirm });
  const preview = useM(() => api.put(`/platform/orgs/${id}/config`, body(false)).then((r) => r.data), (r) => setPrev(r.preview));
  const save = useM(() => api.put(`/platform/orgs/${id}/config`, body(true)).then((r) => r.data), () => setPrev(null), "Configuration enregistrée");
  const prodPrev = useM((k) => api.post(`/platform/orgs/${id}/product`, { product_key: k }).then((r) => ({ k, d: r.data.preview })), setPick);
  const prodApply = useM(() => api.post(`/platform/orgs/${id}/product`, { product_key: pick.k, confirm: true }), () => setPick(null), "Logiciel métier appliqué");
  const status = useM((s) => api.post(`/platform/orgs/${id}/status`, { status: s }), null, "État modifié");
  const lock = useM((l) => api.post(`/platform/orgs/${id}/lock`, { locked: l }), null, "Verrouillage modifié");
  if (isLoading || !d || !catalog || !v) return <Guard><Loading /></Guard>;
  const o = d.org;
  return (
    <Guard>
      <Link to="/platform" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground"><ArrowLeft className="h-4 w-4" />Sociétés</Link>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="text-3xl font-extrabold tracking-tight">{o.name}</h1>
          <div className="mt-1 flex flex-wrap gap-2 text-sm text-muted-foreground"><span>Offre {d.plan.label} ({d.plan.status})</span>{o.is_demo && <Pill>Démo</Pill>}{d.locked && <Pill tone="warn">Verrouillée</Pill>}{d.status === "suspended" && <Pill tone="bad">Suspendue</Pill>}</div></div>
        <div className="flex flex-wrap gap-2">
          <button className={btn} onClick={() => switchOrg(o.id, null)}><LogIn className="h-4 w-4" />Entrer (support)</button>
          <button className={btnGhost} onClick={() => lock.mutate(!d.locked)}>{d.locked ? "Déverrouiller" : "Verrouiller"}</button>
          {!d.locked && <button className={btnGhost} onClick={() => window.confirm(d.status === "suspended" ? "Réactiver cette société ?" : "Suspendre cette société ? Ses membres n'auront plus accès.") && status.mutate(d.status === "suspended" ? "active" : "suspended")}>{d.status === "suspended" ? "Réactiver" : "Suspendre"}</button>}
        </div>
      </div>
      {d.locked && <div className="mb-4 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">Société verrouillée : sa configuration est en lecture seule dans la console. Déverrouillez-la seulement si vous voulez vraiment la modifier.</div>}
      <div className={`${card} mb-4`}>
        <div className="mb-2 text-sm font-semibold">Logiciel métier</div>
        <div className="flex flex-wrap items-end gap-3">
          <L label="Actuel"><div className="text-sm">{d.products.find((p) => p.key === o.product_key)?.name || "Aucun (configuration libre)"}</div></L>
          {!d.locked && <L label="Appliquer"><Sel value="" empty="Choisir…" onChange={(k) => k && prodPrev.mutate(k)} options={d.products.map((p) => [p.key, p.name])} /></L>}
        </div>
      </div>
      <Selector value={v} set={setV} catalog={catalog} origins={{ sections: Object.fromEntries(d.sections.map((s) => [s.key, s.origin])) }} />
      {!d.locked && <div className="mt-4 flex gap-2"><button className={btn} onClick={() => preview.mutate()}>Voir les changements</button></div>}
      {prev && <Modal title="Changements pour la société" onClose={() => setPrev(null)}><Diff d={prev} /><button className={`${btn} mt-4`} disabled={save.isPending} onClick={() => save.mutate()}>Enregistrer</button></Modal>}
      {pick && <Modal title={`Appliquer « ${d.products.find((p) => p.key === pick.k)?.name} »`} onClose={() => setPick(null)}><Diff d={pick.d} /><button className={`${btn} mt-4`} disabled={prodApply.isPending} onClick={() => prodApply.mutate()}>Appliquer</button></Modal>}
      <div className={`${card} mt-6`}><div className="mb-2 text-sm font-semibold">Journal de la société (console)</div>
        {!d.journal.length ? <div className="text-sm text-muted-foreground">Aucune action.</div> : d.journal.map((j) => <div key={j.id || j.at} className="border-t border-border py-1.5 text-sm first:border-0"><span className="text-muted-foreground">{j.at.slice(0, 16).replace("T", " ")} · {j.actor}</span> — {j.action} {j.detail}</div>)}</div>
    </Guard>
  );
}

const EMPTY = { key: "", name: "", description: "", color: "#1f2937", icon: "", logo_url: "", sections: [], modules: [], removed_features: [], vocabulary: {} };

function Products() {
  const { data = [], isLoading } = useQ(["products"], "/platform/products");
  const { data: catalog } = useQ(["catalog"], "/platform/catalog");
  const [edit, setEdit] = useState(null);
  const [apply, setApply] = useState(null);
  const save = useM((p) => (p._new ? api.post("/platform/products", p) : api.put(`/platform/products/${p.key}`, p)).then((r) => r.data), (p) => { setEdit(null); if (!edit?._new) loadApply(p.key); }, "Logiciel métier enregistré");
  const loadApply = (key) => get(`/platform/products/${key}/apply`).then((rows) => setApply({ key, rows, picked: rows.filter((r) => !r.unchanged && !r.locked).map((r) => r.org_id) })).catch((e) => toast.error(errMsg(e)));
  const doApply = useM(() => api.post(`/platform/products/${apply.key}/apply`, { org_ids: apply.picked }), () => setApply(null), "Appliqué aux sociétés");
  if (isLoading || !catalog) return <Loading />;
  return (
    <div>
      <div className="mb-4 flex justify-end"><button className={btn} onClick={() => setEdit({ ...EMPTY, _new: true })}><Plus className="h-4 w-4" />Nouveau logiciel métier</button></div>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {data.map((p) => (
          <div key={p.key} className={card}>
            <div className="flex items-center gap-2"><span className="h-3 w-3 rounded-full" style={{ background: p.color }} /><div className="font-semibold">{p.name}</div></div>
            <p className="mt-1 text-sm text-muted-foreground">{p.description}</p>
            <div className="mt-2 text-xs text-muted-foreground">{p.sections.length} rubriques · modules : {p.modules.join(", ") || "—"} · {p.orgs} société(s)</div>
            <div className="mt-3 flex gap-2"><button className={btnGhost} onClick={() => setEdit(structuredClone(p))}>Modifier</button>{p.orgs > 0 && <button className={btnGhost} onClick={() => loadApply(p.key)}>Appliquer aux sociétés</button>}</div>
          </div>
        ))}
      </div>
      {edit && (
        <Modal title={edit._new ? "Nouveau logiciel métier" : edit.name} onClose={() => setEdit(null)} wide>
          <div className="mb-4 grid gap-3 sm:grid-cols-4">
            <L label="Clé (minuscules)"><Txt value={edit.key} disabled={!edit._new} onChange={(key) => setEdit({ ...edit, key })} /></L>
            <L label="Nom commercial" className="sm:col-span-2"><Txt value={edit.name} onChange={(name) => setEdit({ ...edit, name })} /></L>
            <L label="Couleur"><input type="color" className="h-10 w-full rounded-lg border border-border" value={edit.color} onChange={(e) => setEdit({ ...edit, color: e.target.value })} /></L>
            <L label="Description" className="sm:col-span-4"><textarea className={areaCls} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></L>
            <L label="Vocabulaire (une ligne par mot : clé=libellé, ex. guests=Couverts)" className="sm:col-span-4"><textarea className={areaCls} value={Object.entries(edit.vocabulary || {}).map(([k, x]) => `${k}=${x}`).join("\n")} onChange={(e) => setEdit({ ...edit, vocabulary: Object.fromEntries(e.target.value.split("\n").map((l) => l.split("=")).filter((x) => x.length === 2 && x[0].trim()).map(([k, x]) => [k.trim(), x.trim()])) })} /></L>
          </div>
          <Selector value={{ sections: edit.sections, modules: edit.modules, removed: edit.removed_features }} set={(x) => setEdit({ ...edit, sections: x.sections, modules: x.modules, removed_features: x.removed })} catalog={catalog} />
          <p className="mt-3 text-xs text-muted-foreground">Modifier un logiciel métier ne change aucune société tant que vous ne cliquez pas « Appliquer aux sociétés ».</p>
          <button className={`${btn} mt-4`} disabled={!edit.key || !edit.name || save.isPending} onClick={() => save.mutate(edit)}>Enregistrer</button>
        </Modal>
      )}
      {apply && (
        <Modal title="Appliquer aux sociétés" onClose={() => setApply(null)} wide>
          {apply.rows.map((r) => (
            <div key={r.org_id} className="border-t border-border py-3 first:border-0">
              <label className="flex items-center gap-2 font-medium"><input type="checkbox" disabled={r.unchanged || r.locked} checked={apply.picked.includes(r.org_id)} onChange={(e) => setApply({ ...apply, picked: e.target.checked ? [...apply.picked, r.org_id] : apply.picked.filter((x) => x !== r.org_id) })} />{r.name}{r.locked && <Pill tone="warn">Verrouillée</Pill>}{r.unchanged && <Pill>À jour</Pill>}</label>
              {!r.unchanged && <div className="ml-6 mt-1"><Diff d={r.diff} /></div>}
            </div>
          ))}
          <button className={`${btn} mt-4`} disabled={!apply.picked.length || doApply.isPending} onClick={() => doApply.mutate()}>Appliquer à {apply.picked.length} société(s)</button>
        </Modal>
      )}
    </div>
  );
}

function Journal() {
  const { data = [], isLoading } = useQ(["journal"], "/platform/journal");
  if (isLoading) return <Loading />;
  return (
    <div className="overflow-x-auto rounded-2xl border border-border">
      <table className="w-full text-sm"><thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr><th className="p-3">Date</th><th className="p-3">Par</th><th className="p-3">Action</th><th className="p-3">Cible</th><th className="p-3">Détail</th></tr></thead>
        <tbody>{data.map((j, i) => <tr key={j.id || i} className="border-t border-border"><td className="p-3 whitespace-nowrap">{j.at.slice(0, 16).replace("T", " ")}</td><td className="p-3">{j.actor}</td><td className="p-3">{j.action}</td><td className="p-3">{j.target}</td><td className="p-3 text-muted-foreground">{j.detail}</td></tr>)}</tbody></table>
    </div>
  );
}
