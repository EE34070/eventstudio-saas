import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Plus, Sparkles, CalendarDays, UtensilsCrossed, ChefHat, Building2, FileText, Settings as Cog, LayoutGrid, ListChecks, Handshake } from "lucide-react";
import { PageHeader, Loading } from "@/components/common";
import { useMe } from "@/context/MeContext";
import { BOOKING_LABEL, Check, L, Modal, NumIn, Pill, R, SLOT_LABEL, STATUS_LABEL, Sel, Stat, Txt, areaCls, btn, btnGhost, card, fmtDay, money, num, send, tr, useRm, useRq } from "./core";
import Carte from "./Carte";
import Cuisine from "./Cuisine";
import { Establishments, Forms, Settings } from "./Etablissements";
import Partners from "./Partenaires";

const TABS = [
  ["dashboard", "Tableau de bord", LayoutGrid], ["evenements", "Événements", ListChecks], ["calendrier", "Calendrier", CalendarDays], ["carte", "Carte & formules", UtensilsCrossed],
  ["cuisine", "Cuisine & coûts", ChefHat], ["espaces", "Établissements & espaces", Building2], ["prestataires", "Prestataires sélectionnés", Handshake], ["formulaires", "Formulaires", FileText], ["reglages", "Réglages", Cog],
];

export default function Restaurant() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "dashboard";
  const { data: meta } = useRq(["meta"], `${R}/meta`, { staleTime: 600000 });
  return (
    <div>
      <PageHeader title="Restaurant" subtitle="Privatisations, groupes et séminaires : espaces, menus, fiches techniques, brigade, formulaire client et paiement en ligne." />
      <div className="mb-6 flex flex-wrap gap-1.5 border-b border-border pb-3">
        {TABS.map(([k, label, Icon]) => (
          <button key={k} onClick={() => setSp({ tab: k })} className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm ${tab === k ? "bg-foreground text-background" : "hover:bg-accent"}`} data-testid={`rs-tab-${k}`}>
            <Icon className="h-4 w-4" />{label}
          </button>
        ))}
      </div>
      {!meta ? <Loading /> : (
        <>
          {tab === "dashboard" && <Dashboard />}
          {tab === "evenements" && <Events meta={meta} />}
          {tab === "calendrier" && <Calendar />}
          {tab === "carte" && <Carte meta={meta} />}
          {tab === "cuisine" && <Cuisine meta={meta} />}
          {tab === "espaces" && <Establishments meta={meta} />}
          {tab === "prestataires" && <Partners />}
          {tab === "formulaires" && <Forms />}
          {tab === "reglages" && <Settings meta={meta} />}
        </>
      )}
    </div>
  );
}

function EvList({ title, rows, extra }) {
  return (
    <div className={card}>
      <div className="mb-2 text-sm font-semibold">{title} <span className="text-muted-foreground">({rows?.length || 0})</span></div>
      {!rows?.length ? <div className="text-sm text-muted-foreground">Rien à signaler.</div> : (
        <ul className="space-y-1.5 text-sm">
          {rows.slice(0, 8).map((e) => <li key={e.id} className="flex justify-between gap-2"><Link className="truncate underline-offset-2 hover:underline" to={`/restaurant/evenements/${e.id}`}>{e.title || "Événement"}</Link><span className="shrink-0 text-muted-foreground">{extra ? extra(e) : e.date}</span></li>)}
        </ul>
      )}
    </div>
  );
}

function Dashboard() {
  const { data: d, isLoading } = useRq(["dashboard"], `${R}/dashboard`);
  if (isLoading || !d) return <Loading />;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="CA privatisations du mois (HT)" value={money(d.month_revenue_ht)} hint={`À venir : ${money(d.upcoming_revenue_ht)}`} />
        <Stat label="Ticket moyen par couvert" value={d.avg_ticket_per_cover ? money(d.avg_ticket_per_cover) : "—"} />
        <Stat label="Occupation des espaces (30 j)" value={`${d.occupancy_30d} %`} hint="Créneaux midi et soir" />
        <Stat label="Satisfaction" value={d.satisfaction ? `${d.satisfaction} / 5` : "—"} hint={d.food_cost_ratio ? `Coût matière moyen des menus : ${d.food_cost_ratio} %` : undefined} />
      </div>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        <EvList title="Demandes en attente de réponse" rows={d.pending_requests} />
        <EvList title="Options qui expirent (48 h)" rows={d.options_expiring} extra={(e) => (e.expires_at || "").slice(0, 10)} />
        <EvList title="Acomptes en attente" rows={d.deposits_pending} />
        <EvList title="Nombre de couverts à confirmer" rows={d.covers_to_confirm} />
        <EvList title="Pré-commandes incomplètes" rows={d.preorders_incomplete} extra={(e) => `${e.missing} manquant(s)`} />
        <EvList title="Cette semaine, brigade incomplète" rows={d.week_without_staff} />
      </div>
    </div>
  );
}

const EMPTY_EV = { title: "", client: { first_name: "", last_name: "", company: "", email: "", phone: "", language: "fr-FR" }, block: { establishment_id: "", space_ids: [], layout: "seated", date: "", slot: "soir", event_type: "Anniversaire", covers_estimated: 20, package_id: "", menus: [], extras: [], allergies: [], diets: [], notes: "" } };

export function NewEvent({ meta, onClose, initial }) {
  const nav = useNavigate();
  const [f, setF] = useState(initial || EMPTY_EV);
  const [ai, setAi] = useState("");
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const { data: spaces = [] } = useRq(["spaces"], `${R}/catalog/spaces`);
  const { data: pkgs = [] } = useRq(["packages"], `${R}/catalog/packages`);
  const { data: menus = [] } = useRq(["menus"], `${R}/catalog/menus`);
  const b = f.block;
  const estId = b.establishment_id || ests[0]?.id || "";
  const setB = (patch) => setF({ ...f, block: { ...b, ...patch } });
  const setC = (patch) => setF({ ...f, client: { ...f.client, ...patch } });
  const analyze = useRm(() => send("post", `${R}/ai/analyze`, { text: ai }), (o) => {
    setF({ ...f, client: { ...f.client, ...(o.client || {}) }, block: { ...b, event_type: o.event_type || b.event_type, date: o.date || b.date, slot: o.slot || b.slot, covers_estimated: o.covers || b.covers_estimated,
      layout: o.layout || b.layout, diets: o.diets || [], allergies: o.allergies || [], establishment_id: o.suggested?.establishment_id || b.establishment_id, space_ids: o.suggested?.space_ids?.length ? o.suggested.space_ids : b.space_ids,
      package_id: o.suggested?.package_id || b.package_id, notes: [o.summary, o.questions_to_ask?.length ? `À demander : ${o.questions_to_ask.join(" ; ")}` : ""].filter(Boolean).join("\n") } });
  }, "Demande analysée : vérifiez les champs");
  const create = useRm(() => send("post", `${R}/events`, { ...f, block: { ...b, establishment_id: estId, covers_estimated: num(b.covers_estimated) } }), (r) => { onClose(); nav(`/restaurant/evenements/${r.id}`); }, "Événement créé");
  const estSpaces = spaces.filter((s) => s.establishment_id === estId && s.kind !== "guest_room_block");
  return (
    <Modal title="Nouvel événement au restaurant" onClose={onClose} wide>
      <div className="mb-4 rounded-xl border border-dashed border-border p-3">
        <div className="mb-1 flex items-center gap-1.5 text-sm font-medium"><Sparkles className="h-4 w-4" />Coller une demande (e-mail, texto, message)</div>
        <textarea className={areaCls} value={ai} onChange={(e) => setAi(e.target.value)} placeholder="Bonjour, nous serions 30 pour l'anniversaire de Julie le samedi 12 juin au soir…" />
        <button className={`${btnGhost} mt-2`} disabled={ai.length < 3 || analyze.isPending} onClick={() => analyze.mutate()}>Analyser avec l'IA</button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Prénom"><Txt value={f.client.first_name} onChange={(v) => setC({ first_name: v })} /></L>
        <L label="Nom"><Txt value={f.client.last_name} onChange={(v) => setC({ last_name: v })} /></L>
        <L label="Société"><Txt value={f.client.company} onChange={(v) => setC({ company: v })} /></L>
        <L label="E-mail"><Txt type="email" value={f.client.email} onChange={(v) => setC({ email: v })} /></L>
        <L label="Téléphone"><Txt value={f.client.phone} onChange={(v) => setC({ phone: v })} /></L>
        <L label="Langue"><Sel value={f.client.language} onChange={(v) => setC({ language: v })} options={[["fr-FR", "Français"], ["en-US", "Anglais"]]} /></L>
      </div>
      <hr className="my-4 border-border" />
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Établissement"><Sel value={estId} onChange={(v) => setB({ establishment_id: v, space_ids: [] })} options={ests.map((e) => [e.id, e.name])} /></L>
        <L label="Type"><Sel value={b.event_type} onChange={(v) => setB({ event_type: v })} options={meta.event_types} /></L>
        <L label="Date"><Txt type="date" value={b.date} onChange={(v) => setB({ date: v })} /></L>
        <L label="Créneau"><Sel value={b.slot} onChange={(v) => setB({ slot: v })} options={Object.entries(SLOT_LABEL)} /></L>
        <L label="Configuration"><Sel value={b.layout} onChange={(v) => setB({ layout: v })} options={Object.entries(meta.layouts)} /></L>
        <L label="Couverts estimés"><NumIn value={b.covers_estimated} onChange={(v) => setB({ covers_estimated: v })} /></L>
        <L label="Formule"><Sel value={b.package_id} onChange={(v) => setB({ package_id: v })} empty="—" options={pkgs.map((p) => [p.id, tr(p.name)])} /></L>
        <L label="Menu"><Sel value={b.menus[0]?.menu_id || ""} onChange={(v) => setB({ menus: v ? [{ menu_id: v }] : [] })} empty="—" options={menus.map((m) => [m.id, tr(m.name)])} /></L>
      </div>
      <div className="mt-3"><div className="mb-1 text-xs font-medium text-muted-foreground">Espaces (option posée à la création)</div>
        <div className="flex flex-wrap gap-3">{estSpaces.map((s) => <Check key={s.id} label={`${tr(s.name)} (${s.capacities?.[b.layout] || 0})`} checked={b.space_ids.includes(s.id)} onChange={(on) => setB({ space_ids: on ? [...b.space_ids, s.id] : b.space_ids.filter((x) => x !== s.id) })} />)}</div>
      </div>
      <L label="Notes" className="mt-3"><textarea className={areaCls} value={b.notes} onChange={(e) => setB({ notes: e.target.value })} /></L>
      <div className="mt-5 flex gap-2"><button className={btn} disabled={!b.date || !estId || create.isPending} onClick={() => create.mutate()}>Créer l'événement</button><button className={btnGhost} onClick={onClose}>Annuler</button></div>
    </Modal>
  );
}

function Events({ meta }) {
  const nav = useNavigate();
  const { can } = useMe();
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("upcoming");
  const { data = [], isLoading } = useRq(["events", filter], `${R}/events`, { params: filter === "upcoming" ? { upcoming: true } : filter ? { status: filter } : {} });
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Sel value={filter} onChange={setFilter} options={[["upcoming", "À venir"], ["", "Tous"], ["demande", "Nouvelles demandes"], ["confirme", "Confirmés"], ["annule", "Annulés"]]} style={{ width: 220 }} />
        {can("events:write") && <button className={btn} onClick={() => setCreating(true)} data-testid="rs-new-event"><Plus className="h-4 w-4" />Nouvel événement</button>}
      </div>
      {isLoading ? <Loading /> : !data.length ? <div className="text-sm text-muted-foreground">Aucun événement. Les demandes du formulaire en ligne arrivent ici automatiquement.</div> : (
        <div className="overflow-x-auto rounded-2xl border border-border">
          <table className="w-full text-sm">
            <thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr><th className="p-3">Date</th><th className="p-3">Événement</th><th className="p-3">Espaces</th><th className="p-3">Couverts</th><th className="p-3">Réservation</th><th className="p-3">Statut</th></tr></thead>
            <tbody>
              {data.map((e) => (
                <tr key={e.id} className="cursor-pointer border-t border-border hover:bg-accent/50" onClick={() => nav(`/restaurant/evenements/${e.id}`)}>
                  <td className="p-3 whitespace-nowrap">{e.date} · {SLOT_LABEL[e.slot] || ""}</td>
                  <td className="p-3"><div className="font-medium">{e.title}</div><div className="text-xs text-muted-foreground">{e.event_type} · {e.establishment}{e.source === "online_form" ? " · formulaire en ligne" : ""}</div></td>
                  <td className="p-3">{e.spaces.join(", ") || "—"}</td>
                  <td className="p-3">{e.covers}{e.covers_guaranteed ? " (garanti)" : ""}</td>
                  <td className="p-3">{e.booking ? <Pill tone={e.booking.status === "confirmed" ? "ok" : "warn"}>{BOOKING_LABEL[e.booking.status]}{e.booking.option_expires_at ? ` → ${e.booking.option_expires_at.slice(0, 10)}` : ""}</Pill> : "—"}</td>
                  <td className="p-3"><Pill tone={e.status === "annule" ? "bad" : e.status === "demande" ? "warn" : "ok"}>{STATUS_LABEL[e.status] || e.status}</Pill></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {creating && <NewEvent meta={meta} onClose={() => setCreating(false)} />}
    </div>
  );
}

function Calendar() {
  const today = new Date().toISOString().slice(0, 10);
  const [start, setStart] = useState(today);
  const end = useMemo(() => { const d = new Date(`${start}T12:00:00`); d.setDate(d.getDate() + 30); return d.toISOString().slice(0, 10); }, [start]);
  const [est, setEst] = useState("");
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const { data: spaces = [] } = useRq(["spaces"], `${R}/catalog/spaces`);
  const { data: rows = [], isLoading } = useRq(["calendar", start, est], `${R}/calendar`, { params: { start, end, establishment_id: est } });
  const [blk, setBlk] = useState(null);
  const block = useRm(() => send("post", `${R}/bookings/block`, blk), () => setBlk(null), "Espace bloqué");
  const unblock = useRm((id) => send("delete", `${R}/bookings/${id}`), null, "Blocage levé");
  const names = Object.fromEntries(spaces.map((s) => [s.id, tr(s.name)]));
  const byDay = rows.reduce((m, r) => ({ ...m, [r.date]: [...(m[r.date] || []), r] }), {});
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <L label="À partir du"><Txt type="date" value={start} onChange={setStart} /></L>
        <L label="Établissement"><Sel value={est} onChange={setEst} empty="Tous" options={ests.map((e) => [e.id, e.name])} /></L>
        <button className={btnGhost} onClick={() => setBlk({ establishment_id: ests[0]?.id || "", space_ids: [], date: start, start: "00:00", end: "23:59", note: "" })}>Bloquer un espace</button>
      </div>
      {isLoading ? <Loading /> : !rows.length ? <div className="text-sm text-muted-foreground">Aucune réservation sur les 30 prochains jours.</div> : (
        <div className="space-y-3">
          {Object.entries(byDay).map(([d, list]) => (
            <div key={d} className={card}>
              <div className="mb-2 font-semibold capitalize">{fmtDay(d)}</div>
              {list.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-1.5 text-sm first:border-0">
                  <span>{r.start}–{r.end} · {(r.space_ids || []).map((s) => names[s]).join(" + ")}</span>
                  <span className="flex items-center gap-2">
                    {r.event_id ? <Link className="underline" to={`/restaurant/evenements/${r.event_id}`}>{r.event_title}{r.covers ? ` (${r.covers})` : ""}</Link> : <span className="text-muted-foreground">{r.note || "Bloqué"}</span>}
                    <Pill tone={r.status === "confirmed" ? "ok" : r.status === "blocked" ? "bad" : "warn"}>{BOOKING_LABEL[r.status]}</Pill>
                    {r.status === "blocked" && <button className="text-xs underline" onClick={() => unblock.mutate(r.id)}>Lever</button>}
                  </span>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
      {blk && (
        <Modal title="Bloquer un espace (fermeture, travaux…)" onClose={() => setBlk(null)}>
          <div className="grid gap-3 sm:grid-cols-2">
            <L label="Établissement"><Sel value={blk.establishment_id} onChange={(v) => setBlk({ ...blk, establishment_id: v, space_ids: [] })} options={ests.map((e) => [e.id, e.name])} /></L>
            <L label="Date"><Txt type="date" value={blk.date} onChange={(v) => setBlk({ ...blk, date: v })} /></L>
            <L label="De"><Txt type="time" value={blk.start} onChange={(v) => setBlk({ ...blk, start: v })} /></L>
            <L label="À"><Txt type="time" value={blk.end} onChange={(v) => setBlk({ ...blk, end: v })} /></L>
            <L label="Motif" className="sm:col-span-2"><Txt value={blk.note} onChange={(v) => setBlk({ ...blk, note: v })} /></L>
          </div>
          <div className="mt-3 flex flex-wrap gap-3">{spaces.filter((s) => s.establishment_id === blk.establishment_id).map((s) => <Check key={s.id} label={tr(s.name)} checked={blk.space_ids.includes(s.id)} onChange={(on) => setBlk({ ...blk, space_ids: on ? [...blk.space_ids, s.id] : blk.space_ids.filter((x) => x !== s.id) })} />)}</div>
          <button className={`${btn} mt-4`} disabled={!blk.space_ids.length} onClick={() => block.mutate()}>Bloquer</button>
        </Modal>
      )}
    </div>
  );
}
