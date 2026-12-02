import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, Copy, FileDown, Send, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Loading } from "@/components/common";
import { useMe } from "@/context/MeContext";
import { BOOKING_LABEL, Check, L, Modal, NumIn, Pill, R, SLOT_LABEL, STATUS_LABEL, Sel, Txt, areaCls, btn, btnGhost, card, copy, download, money, num, send, tr, useRm, useRq } from "./core";
import { EventPartners } from "./Partenaires";

const TABS = [["infos", "Événement"], ["chiffrage", "Chiffrage & devis"], ["cuisine", "Cuisine & allergies"], ["preco", "Pré-commandes"], ["brigade", "Brigade"], ["client", "Client & relances"]];

export default function EventPage() {
  const { id } = useParams();
  const { can } = useMe();
  const { data: d, isLoading } = useRq(["event", id], `${R}/events/${id}`);
  const { data: meta } = useRq(["meta"], `${R}/meta`, { staleTime: 600000 });
  const [tab, setTab] = useState("infos");
  const [cancel, setCancel] = useState(false);
  if (isLoading || !d || !meta) return <Loading />;
  const w = can("events:write");
  const ev = d.event;
  return (
    <div>
      <Link to="/restaurant?tab=evenements" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground"><ArrowLeft className="h-4 w-4" />Événements du restaurant</Link>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight">{ev.title}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span>{d.block.date} · {SLOT_LABEL[d.block.slot]} · {d.establishment.name}</span>
            <Pill tone={ev.status === "annule" ? "bad" : ev.status === "demande" ? "warn" : "ok"}>{STATUS_LABEL[ev.status] || ev.status}</Pill>
            {d.booking ? <Pill tone={d.booking.status === "confirmed" ? "ok" : "warn"}>{BOOKING_LABEL[d.booking.status]}{d.booking.option_expires_at ? ` jusqu'au ${d.booking.option_expires_at.slice(0, 10)}` : ""}</Pill> : <Pill>Aucun espace réservé</Pill>}
            <Link className="underline" to={`/evenements/${ev.id}`}>Fiche événement complète</Link>
          </div>
        </div>
        {w && ev.status !== "annule" && <Actions d={d} onCancel={() => setCancel(true)} />}
      </div>
      {d.alerts.length > 0 && <div className="mb-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><div>{d.alerts.map((a, i) => <div key={i}>{a.who} : <b>{a.dish}</b> contient {a.allergens.join(", ")}{a.alternatives?.length ? ` — alternative : ${a.alternatives.join(", ")}` : ""}</div>)}</div></div>}
      <div className="mb-5 flex flex-wrap gap-1.5 border-b border-border pb-3">{TABS.map(([k, l]) => <button key={k} className={tab === k ? btn : btnGhost} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "infos" && <BlockEditor d={d} meta={meta} write={w} />}
      {tab === "chiffrage" && <Pricing d={d} write={w} />}
      {tab === "cuisine" && <Kitchen d={d} meta={meta} write={w} />}
      {tab === "preco" && <Preorders d={d} write={w} />}
      {tab === "brigade" && <Staff d={d} meta={meta} write={w} />}
      {tab === "client" && <ClientSide d={d} write={w} />}
      {cancel && <Cancel d={d} onClose={() => setCancel(false)} />}
    </div>
  );
}

function Actions({ d, onCancel }) {
  const id = d.event.id;
  const confirm = useRm(() => send("post", `${R}/events/${id}/confirm`), null, "Réservation confirmée");
  const quote = useRm(() => send("post", `${R}/events/${id}/quote`), (q) => toast.success(`Devis ${q.number} à jour`));
  return (
    <div className="flex flex-wrap gap-2">
      {d.booking?.status !== "confirmed" && d.block.space_ids?.length > 0 && <button className={btnGhost} onClick={() => confirm.mutate()}>Confirmer l'espace</button>}
      <button className={btn} disabled={quote.isPending} onClick={() => quote.mutate()}>{d.quotes.some((q) => q.status === "brouillon") ? "Recalculer le devis" : "Générer le devis"}</button>
      <button className={btnGhost} onClick={onCancel}>Annuler l'événement</button>
    </div>
  );
}

const toForm = (b) => ({ ...b, partners: b.partners || [], space_ids: b.space_ids || [], menus: b.menus || [], extras: b.extras || [], allergies: b.allergies || [], diets: b.diets || [], staff: b.staff || [] });

function BlockEditor({ d, meta, write }) {
  const [b, setB] = useState(toForm(d.block));
  useEffect(() => setB(toForm(d.block)), [d.block]);
  const { data: spaces = [] } = useRq(["spaces"], `${R}/catalog/spaces`);
  const { data: pkgs = [] } = useRq(["packages"], `${R}/catalog/packages`);
  const { data: menus = [] } = useRq(["menus"], `${R}/catalog/menus`);
  const { data: extras = [] } = useRq(["extras"], `${R}/catalog/extras`);
  const clean = (x) => ({ ...x, covers_estimated: num(x.covers_estimated), covers_guaranteed: num(x.covers_guaranteed), corkage_bottles: num(x.corkage_bottles), late_hours: num(x.late_hours), hours: num(x.hours),
    menus: x.menus.map((m) => ({ ...m, qty: num(m.qty) })), extras: x.extras.map((m) => ({ ...m, qty: num(m.qty) })) });
  const save = useRm((force) => send("put", `${R}/events/${d.event.id}/block${force ? "?force=true" : ""}`, clean(b)), null, "Événement enregistré");
  const set = (patch) => setB({ ...b, ...patch });
  const est = spaces.filter((s) => s.establishment_id === b.establishment_id && s.kind !== "guest_room_block");
  return (
    <div className="space-y-4">
      <div className={card}>
        <div className="grid gap-3 sm:grid-cols-4">
          <L label="Date"><Txt type="date" value={b.date} onChange={(date) => set({ date })} /></L>
          <L label="Créneau"><Sel value={b.slot} onChange={(slot) => set({ slot })} options={Object.entries(SLOT_LABEL)} /></L>
          <L label="Arrivée"><Txt type="time" value={b.start} onChange={(start) => set({ start })} /></L>
          <L label="Fin"><Txt type="time" value={b.end} onChange={(end) => set({ end })} /></L>
          <L label="Type"><Sel value={b.event_type} onChange={(event_type) => set({ event_type })} options={meta.event_types} /></L>
          <L label="Configuration"><Sel value={b.layout} onChange={(layout) => set({ layout })} options={Object.entries(meta.layouts)} /></L>
          <L label="Couverts estimés"><NumIn value={b.covers_estimated} onChange={(covers_estimated) => set({ covers_estimated })} /></L>
          <L label="Couverts garantis"><NumIn value={b.covers_guaranteed} onChange={(covers_guaranteed) => set({ covers_guaranteed })} /></L>
          <L label="Nombre définitif avant le"><Txt type="date" value={b.guarantee_deadline} onChange={(guarantee_deadline) => set({ guarantee_deadline })} /></L>
          <L label="Service à"><Txt type="time" value={b.service_time} onChange={(service_time) => set({ service_time })} /></L>
          <L label="Contact sur place" className="sm:col-span-2"><Txt value={b.contact_onsite} onChange={(contact_onsite) => set({ contact_onsite })} /></L>
        </div>
        <div className="mt-3"><div className="mb-1 text-xs font-medium text-muted-foreground">Espaces</div>
          <div className="flex flex-wrap gap-3">{est.map((s) => <Check key={s.id} label={`${tr(s.name)} (${s.capacities?.[b.layout] || 0})`} checked={b.space_ids.includes(s.id)} onChange={(on) => set({ space_ids: on ? [...b.space_ids, s.id] : b.space_ids.filter((x) => x !== s.id) })} />)}</div>
          {d.block.requested_space_ids?.length > 0 && !b.space_ids.length && <div className="mt-1 text-xs text-amber-700">Espace pressenti par le formulaire : {d.block.requested_space_ids.map((s) => tr(spaces.find((x) => x.id === s)?.name)).join(" + ")}</div>}
        </div>
      </div>
      <div className={card}>
        <div className="grid gap-3 sm:grid-cols-2">
          <L label="Formule"><Sel value={b.package_id} onChange={(package_id) => set({ package_id })} empty="—" options={pkgs.map((p) => [p.id, tr(p.name)])} /></L>
        </div>
        <div className="mt-3 text-sm font-semibold">Menus</div>
        {b.menus.map((m, i) => <div key={i} className="mt-2 grid grid-cols-[1fr_120px_auto] gap-2"><Sel value={m.menu_id} onChange={(menu_id) => set({ menus: b.menus.map((x, j) => (j === i ? { ...x, menu_id } : x)) })} options={menus.map((x) => [x.id, `${tr(x.name)} — ${money(x.price)}`])} />
          <NumIn placeholder="Qté (défaut : couverts)" value={m.qty || ""} onChange={(qty) => set({ menus: b.menus.map((x, j) => (j === i ? { ...x, qty } : x)) })} /><button className="text-sm text-red-600" onClick={() => set({ menus: b.menus.filter((_, j) => j !== i) })}>×</button></div>)}
        <button className={`${btnGhost} mt-2`} disabled={!menus.length} onClick={() => set({ menus: [...b.menus, { menu_id: menus[0]?.id, qty: 0 }] })}>Ajouter un menu</button>
        <div className="mt-4 text-sm font-semibold">Forfaits boissons et options</div>
        {b.extras.map((m, i) => <div key={i} className="mt-2 grid grid-cols-[1fr_120px_auto] gap-2"><Sel value={m.extra_id} onChange={(extra_id) => set({ extras: b.extras.map((x, j) => (j === i ? { ...x, extra_id } : x)) })} options={extras.map((x) => [x.id, `${tr(x.name)} — ${money(x.price)}`])} />
          <NumIn placeholder="Qté (défaut selon l'unité)" value={m.qty || ""} onChange={(qty) => set({ extras: b.extras.map((x, j) => (j === i ? { ...x, qty } : x)) })} /><button className="text-sm text-red-600" onClick={() => set({ extras: b.extras.filter((_, j) => j !== i) })}>×</button></div>)}
        <button className={`${btnGhost} mt-2`} disabled={!extras.length} onClick={() => set({ extras: [...b.extras, { extra_id: extras[0]?.id, qty: 0 }] })}>Ajouter un forfait ou une option</button>
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          <L label="Bouteilles apportées"><NumIn value={b.corkage_bottles} onChange={(corkage_bottles) => set({ corkage_bottles })} /></L>
          <L label="Heures tardives"><NumIn value={b.late_hours} onChange={(late_hours) => set({ late_hours })} /></L>
          <div className="flex items-end gap-4 sm:col-span-2"><Check label="Gâteau apporté par le client" checked={b.cake_brought} onChange={(cake_brought) => set({ cake_brought })} /><Check label="Vestiaire" checked={b.cloakroom} onChange={(cloakroom) => set({ cloakroom })} /></div>
        </div>
      </div>
      <div className={card}>
        <EventPartners value={b.partners} onChange={(partners) => set({ partners })} establishmentId={b.establishment_id} write={write} />
      </div>
      <div className={card}>
        <L label="Notes"><textarea className={areaCls} value={b.notes} onChange={(e) => set({ notes: e.target.value })} /></L>
        <L label="Prestataires présents (heures d'arrivée, contraintes du lieu)" className="mt-3"><textarea className={areaCls} value={b.providers_notes} onChange={(e) => set({ providers_notes: e.target.value })} /></L>
        {(d.block.notes_client || d.block.providers_client) && <div className="mt-3 rounded-lg bg-secondary p-3 text-sm"><div className="font-medium">Saisi par le client</div>{d.block.notes_client && <div>{d.block.notes_client}</div>}{d.block.providers_client && <div>Prestataires : {d.block.providers_client}</div>}</div>}
      </div>
      {write && <div className="flex gap-2"><button className={btn} disabled={save.isPending} onClick={() => save.mutate(false)}>Enregistrer</button><button className={btnGhost} onClick={() => save.mutate(true)} title="Enregistrer même si l'espace est déjà réservé">Forcer (conflit)</button></div>}
    </div>
  );
}

function Pricing({ d }) {
  const c = d.calc;
  return (
    <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
      <div className={card}>
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="py-2">Ligne</th><th>Qté</th><th>PU HT</th><th>Taxe</th><th className="text-right">Total HT</th></tr></thead>
          <tbody>{c.lines.map((l, i) => <tr key={i} className="border-t border-border"><td className="py-2">{l.label}{l.description && <div className="text-xs text-muted-foreground">{l.description}</div>}</td><td>{l.qty}</td><td>{money(l.unit_price, c.currency)}</td><td>{l.vat} %</td><td className="text-right">{money(l.ht, c.currency)}</td></tr>)}</tbody>
        </table>
        {c.notes.length > 0 && <div className="mt-2 text-xs text-amber-700">{c.notes.join(" ; ")}</div>}
      </div>
      <div className="space-y-4">
        <div className={card}>
          <div className="flex justify-between text-sm"><span>Total HT</span><b>{money(c.total_ht, c.currency)}</b></div>
          {c.taxes.map((t) => <div key={t.label} className="flex justify-between text-sm text-muted-foreground"><span>{t.label}</span><span>{money(t.amount, c.currency)}</span></div>)}
          {c.service_charge_untaxed > 0 && <div className="flex justify-between text-sm text-muted-foreground"><span>Frais de service (non taxés)</span><span>{money(c.service_charge_untaxed, c.currency)}</span></div>}
          <div className="mt-2 flex justify-between border-t border-border pt-2"><span>Total TTC</span><b>{money(c.total_ttc, c.currency)}</b></div>
          {c.min_spend > 0 && <div className="mt-2 text-xs text-muted-foreground">Minimum de dépense {money(c.min_spend, c.currency)} HT · restauration et boissons {money(c.fnb_ht, c.currency)}</div>}
          <div className="mt-1 text-xs text-muted-foreground">{d.tax_profile.label} · encaissé : {money(d.paid, c.currency)}</div>
        </div>
        <div className={card}>
          <div className="mb-2 text-sm font-semibold">Devis</div>
          {!d.quotes.length ? <div className="text-sm text-muted-foreground">Aucun devis : « Générer le devis ».</div> : d.quotes.map((q) => <div key={q.id} className="flex justify-between text-sm"><Link className="underline" to="/devis-factures?tab=devis">{q.number}</Link><span>{q.status} · {money(q.total_ttc, c.currency)}</span></div>)}
          <p className="mt-2 text-xs text-muted-foreground">Le devis s'ouvre dans le constructeur habituel (envoi, signature Yousign, CGV, factures).</p>
        </div>
        {d.profitability && <div className={card}>
          <div className="mb-2 text-sm font-semibold">Rentabilité prévisionnelle</div>
          <div className="flex justify-between text-sm"><span>Coût matière</span><span>{money(d.profitability.food_cost, c.currency)}</span></div>
          <div className="flex justify-between text-sm"><span>Coût brigade</span><span>{money(d.profitability.staff_cost, c.currency)}</span></div>
          <div className="mt-1 flex justify-between border-t border-border pt-1 text-sm"><span>Marge HT</span><b>{money(d.profitability.margin_ht, c.currency)} {d.profitability.margin_percent != null && `(${d.profitability.margin_percent} %)`}</b></div>
        </div>}
      </div>
    </div>
  );
}

function Kitchen({ d, meta, write }) {
  const id = d.event.id;
  const [b, setB] = useState(toForm(d.block));
  useEffect(() => setB(toForm(d.block)), [d.block]);
  const save = useRm(() => send("put", `${R}/events/${id}/block?force=true`, { ...b, covers_estimated: num(b.covers_estimated), covers_guaranteed: num(b.covers_guaranteed) }), null, "Enregistré");
  const snap = useRm((s) => send("post", `${R}/events/${id}/function-sheet${s ? "?send=true" : ""}`), null, "Fiche de fonction figée");
  const { data: prod } = useRq(["prod", id], `${R}/events/${id}/production`);
  const fs = d.function_sheet;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Allergies</div>
        {b.allergies.map((a, i) => <div key={i} className="mb-2 grid grid-cols-[1fr_70px_80px_auto] gap-2"><Txt value={a.label} onChange={(label) => setB({ ...b, allergies: b.allergies.map((x, j) => (j === i ? { ...x, label, allergens: [] } : x)) })} />
          <NumIn value={a.count} onChange={(count) => setB({ ...b, allergies: b.allergies.map((x, j) => (j === i ? { ...x, count: num(count) || 1 } : x)) })} /><Txt placeholder="Table" value={a.table} onChange={(table) => setB({ ...b, allergies: b.allergies.map((x, j) => (j === i ? { ...x, table } : x)) })} />
          <button className="text-sm text-red-600" onClick={() => setB({ ...b, allergies: b.allergies.filter((_, j) => j !== i) })}>×</button></div>)}
        <button className={btnGhost} onClick={() => setB({ ...b, allergies: [...b.allergies, { label: "", count: 1, table: "", allergens: [] }] })}>Ajouter une allergie</button>
        <div className="mb-2 mt-4 text-sm font-semibold">Régimes</div>
        {b.diets.map((a, i) => <div key={i} className="mb-2 grid grid-cols-[1fr_70px_auto] gap-2"><Sel value={a.label} onChange={(label) => setB({ ...b, diets: b.diets.map((x, j) => (j === i ? { ...x, label } : x)) })} options={meta.diets.map((x) => x.label)} />
          <NumIn value={a.count} onChange={(count) => setB({ ...b, diets: b.diets.map((x, j) => (j === i ? { ...x, count: num(count) || 1 } : x)) })} /><button className="text-sm text-red-600" onClick={() => setB({ ...b, diets: b.diets.filter((_, j) => j !== i) })}>×</button></div>)}
        <button className={btnGhost} onClick={() => setB({ ...b, diets: [...b.diets, { label: meta.diets[0].label, count: 1 }] })}>Ajouter un régime</button>
        <L label="Notes pour la cuisine" className="mt-4"><textarea className={areaCls} value={b.kitchen_notes} onChange={(e) => setB({ ...b, kitchen_notes: e.target.value })} /></L>
        {write && <button className={`${btn} mt-3`} onClick={() => save.mutate()}>Enregistrer</button>}
      </div>
      <div className="space-y-4">
        <div className={card}>
          <div className="mb-2 text-sm font-semibold">Fiche de fonction (cuisine et salle)</div>
          {fs ? <div className="mb-2 text-sm">Version {fs.version} du {fs.created_at.slice(0, 10)} {fs.sent_at ? "· envoyée" : ""} {fs.changed_since_sent && <Pill tone="warn">modifiée depuis l'envoi</Pill>}</div> : <div className="mb-2 text-sm text-muted-foreground">Aucune version figée.</div>}
          <div className="flex flex-wrap gap-2">
            <button className={btnGhost} onClick={() => download(`${R}/events/${id}/function-sheet/pdf`, `fiche-fonction-${d.event.code || id}.pdf`)}><FileDown className="h-4 w-4" />PDF actuel</button>
            {write && <button className={btnGhost} onClick={() => snap.mutate(false)}>Figer une version</button>}
            {write && <button className={btn} onClick={() => snap.mutate(true)}><Send className="h-4 w-4" />Envoyer à l'équipe</button>}
          </div>
        </div>
        <div className={card}>
          <div className="mb-2 text-sm font-semibold">Portions par plat</div>
          <div className="text-sm">{d.dish_counts.map((x) => `${x.count} × ${x.name}`).join(" · ") || "—"}</div>
          {prod && <><div className="mb-1 mt-3 text-sm font-semibold">Liste de production</div>
            {prod.groups.map((g) => <div key={g.supplier} className="mb-2 text-sm"><div className="font-medium">{g.supplier}</div>{g.items.map((i) => <div key={i.ingredient_id} className="flex justify-between text-muted-foreground"><span>{i.name}</span><span>{i.qty} {i.unit}</span></div>)}</div>)}
            {prod.dishes_without_recipe.length > 0 && <div className="text-xs text-amber-700">Sans fiche technique : {prod.dishes_without_recipe.map((x) => x.name).join(", ")}</div>}</>}
        </div>
      </div>
    </div>
  );
}

function Preorders({ d, write }) {
  const id = d.event.id;
  const { data: menus = [] } = useRq(["menus"], `${R}/catalog/menus`);
  const { data: dishes = [] } = useRq(["dishes"], `${R}/catalog/dishes`);
  const nm = Object.fromEntries(dishes.map((x) => [x.id, tr(x.name)]));
  const chosen = menus.filter((m) => d.block.menus?.some((x) => x.menu_id === m.id));
  const [g, setG] = useState(null);
  const add = useRm(() => send(g.id ? "put" : "post", `${R}/events/${id}/preorders${g.id ? `/${g.id}` : ""}`, g), () => setG(null), "Invité enregistré");
  const del = useRm((pid) => send("delete", `${R}/events/${id}/preorders/${pid}`), null, "Supprimé");
  const link = useRm(() => send("post", `${R}/events/${id}/links/guests`), (r) => copy(r.url));
  const [title, setTitle] = useState(d.block.print_title || d.event.title);
  const saveTitle = useRm(() => send("post", `${R}/events/${id}/print-title`, { title }), null, "Titre enregistré");
  const courses = chosen.flatMap((m) => m.courses);
  return (
    <div className="space-y-4">
      <div className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm"><b>{d.preorders.count}</b> / {d.preorders.expected} invités ont choisi</div>
          <div className="flex flex-wrap gap-2">
            {write && <button className={btnGhost} onClick={() => link.mutate()}><Copy className="h-4 w-4" />Copier le lien invités</button>}
            {write && <button className={btn} disabled={!courses.length} onClick={() => setG({ guest_name: "", table: "", choices: courses.map((c) => ({ course: tr(c.name), dish_id: "" })), allergies: "", diets: [] })}>Ajouter un invité</button>}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <L label="Titre des menus imprimés"><Txt value={title} onChange={setTitle} /></L>
          {write && <button className={btnGhost} onClick={() => saveTitle.mutate()}>Enregistrer</button>}
          <button className={btnGhost} onClick={() => download(`${R}/events/${id}/menus/pdf`, "menus.pdf")}><FileDown className="h-4 w-4" />Menus imprimés</button>
          <button className={btnGhost} disabled={!d.preorders.count} onClick={() => download(`${R}/events/${id}/place-cards/pdf`, "marque-places.pdf")}><FileDown className="h-4 w-4" />Marque-places</button>
        </div>
      </div>
      {d.preorders.rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-border">
          <table className="w-full text-sm"><thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr><th className="p-3">Invité</th><th className="p-3">Table</th><th className="p-3">Choix</th><th className="p-3">Allergies</th><th /></tr></thead>
            <tbody>{d.preorders.rows.map((p) => <tr key={p.id} className="border-t border-border"><td className="cursor-pointer p-3" onClick={() => write && setG(structuredClone(p))}>{p.guest_name}</td><td className="p-3">{p.table}</td><td className="p-3">{(p.choices || []).map((c) => nm[c.dish_id]).filter(Boolean).join(" · ")}</td><td className="p-3">{p.allergies}</td>
              <td className="p-3 text-right">{write && <button className="text-xs text-red-600" onClick={() => del.mutate(p.id)}>Supprimer</button>}</td></tr>)}</tbody></table>
        </div>
      )}
      {g && (
        <Modal title="Invité" onClose={() => setG(null)}>
          <div className="grid gap-3 sm:grid-cols-2"><L label="Nom"><Txt value={g.guest_name} onChange={(guest_name) => setG({ ...g, guest_name })} /></L><L label="Table"><Txt value={g.table} onChange={(table) => setG({ ...g, table })} /></L></div>
          {courses.map((c, i) => <L key={i} label={tr(c.name)} className="mt-3"><Sel value={g.choices[i]?.dish_id || ""} empty="—" onChange={(dish_id) => setG({ ...g, choices: courses.map((cc, j) => ({ course: tr(cc.name), dish_id: j === i ? dish_id : g.choices[j]?.dish_id || "" })) })} options={c.dish_ids.map((x) => [x, nm[x] || x])} /></L>)}
          <L label="Allergies" className="mt-3"><Txt value={g.allergies} onChange={(allergies) => setG({ ...g, allergies })} /></L>
          <button className={`${btn} mt-4`} disabled={!g.guest_name} onClick={() => add.mutate()}>Enregistrer</button>
        </Modal>
      )}
    </div>
  );
}

function Staff({ d, meta, write }) {
  const id = d.event.id;
  const { data } = useRq(["staff", id], `${R}/events/${id}/staff`);
  const apply = useRm(() => send("post", `${R}/events/${id}/staff/apply-needs`), null, "Besoins repris");
  const save = useRm((staff) => send("put", `${R}/events/${id}/block?force=true`, { ...d.block, staff }), null, "Brigade enregistrée");
  const [rows, setRows] = useState(null);
  useEffect(() => { if (data) setRows(structuredClone(data.assigned)); }, [data]);
  if (!data || !rows) return <Loading />;
  return (
    <div className="space-y-4">
      <div className={card}>
        <div className="mb-2 flex items-center justify-between"><div className="text-sm font-semibold">Besoins calculés ({d.preorders.expected} couverts, {meta.layouts[d.block.layout]})</div>{write && <button className={btnGhost} onClick={() => apply.mutate()}>Reprendre les besoins</button>}</div>
        <div className="flex flex-wrap gap-2 text-sm">{data.needs.map((n) => <Pill key={n.role}>{n.count} × {n.label}</Pill>)}</div>
      </div>
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Affectations</div>
        {rows.map((a, i) => (
          <div key={i} className="mb-3 grid gap-2 border-t border-border pt-3 sm:grid-cols-[180px_90px_90px_1fr]">
            <Sel value={a.role} onChange={(role) => setRows(rows.map((x, j) => (j === i ? { ...x, role } : x)))} options={Object.entries(meta.staff_roles)} />
            <NumIn value={a.count} onChange={(count) => setRows(rows.map((x, j) => (j === i ? { ...x, count: num(count) } : x)))} />
            <NumIn value={a.hours} onChange={(hours) => setRows(rows.map((x, j) => (j === i ? { ...x, hours: num(hours) } : x)))} />
            <div className="flex flex-wrap gap-2">{data.team.map((t) => <Check key={t.id} label={t.name} checked={a.member_ids.includes(t.id)} onChange={(on) => setRows(rows.map((x, j) => (j === i ? { ...x, member_ids: on ? [...x.member_ids, t.id] : x.member_ids.filter((m) => m !== t.id) } : x)))} />)}</div>
          </div>
        ))}
        <div className="text-xs text-muted-foreground">Colonnes : poste, nombre, heures, membres de l'équipe. Les extras se recrutent depuis Staff & missions.</div>
        {write && <div className="mt-3 flex gap-2"><button className={btnGhost} onClick={() => setRows([...rows, { role: "serveur", count: 1, hours: 6, member_ids: [] }])}>Ajouter un poste</button><button className={btn} onClick={() => save.mutate(rows)}>Enregistrer</button></div>}
      </div>
    </div>
  );
}

function ClientSide({ d, write }) {
  const id = d.event.id;
  const mk = useRm(({ kind, sendIt }) => send("post", `${R}/events/${id}/links/${kind}${sendIt ? "?send=true" : ""}`), (r) => { copy(r.url); if (r.sent) toast.success("Envoyé au client"); });
  const pay = useRm((kind) => send("post", `${R}/events/${id}/payment-link?kind=${kind}`), (r) => copy(r.url));
  const run = useRm((dry) => send("post", `${R}/events/${id}/reminders/run?dry=${dry}`), (r) => toast.info(r.length ? r.map((x) => x.kind).join(", ") : "Aucune relance due aujourd'hui"));
  const [reply, setReply] = useState("");
  const ai = useRm(() => send("post", `${R}/ai/reply/${id}`), (r) => setReply(r.text));
  const c = d.client;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className={card}>
        <div className="mb-2 text-sm font-semibold">Client</div>
        <div className="text-sm">{[c.first_name, c.last_name].filter(Boolean).join(" ") || c.company || "—"} · {c.email} · {c.phone}</div>
        {write && <div className="mt-3 flex flex-wrap gap-2">
          <button className={btnGhost} onClick={() => mk.mutate({ kind: "prep" })}><Copy className="h-4 w-4" />Lien espace de préparation</button>
          <button className={btn} onClick={() => mk.mutate({ kind: "prep", sendIt: true })}><Send className="h-4 w-4" />Envoyer au client</button>
          <button className={btnGhost} onClick={() => pay.mutate("deposit")}>Lien de paiement de l'acompte</button>
          <button className={btnGhost} onClick={() => pay.mutate("balance")}>Lien de paiement du solde</button>
          <button className={btnGhost} onClick={() => mk.mutate({ kind: "survey", sendIt: true })}>Envoyer le questionnaire</button>
        </div>}
        <p className="mt-2 text-xs text-muted-foreground">Un nouveau lien remplace le précédent. Politique d'annulation : {d.cancellation_policy.tiers.map((t) => `>${t.days_before} j : ${t.retain_pct} % retenus`).join(" · ")}.</p>
        {d.survey?.submitted_at && <div className="mt-3 text-sm">Avis : <b>{d.survey.score}/5</b> {d.survey.comment}</div>}
      </div>
      <div className={card}>
        <div className="mb-2 flex items-center justify-between"><div className="text-sm font-semibold">Relances</div>{write && <div className="flex gap-2"><button className={btnGhost} onClick={() => run.mutate(true)}>Voir celles du jour</button><button className={btnGhost} onClick={() => run.mutate(false)}>Envoyer maintenant</button></div>}</div>
        {!d.reminders.length ? <div className="text-sm text-muted-foreground">Aucune relance envoyée.</div> : d.reminders.map((r) => <div key={r.id} className="flex justify-between border-t border-border py-1.5 text-sm"><span>{r.subject}</span><span className="text-muted-foreground">{r.at.slice(0, 10)} {r.sent ? "" : "· échec"}</span></div>)}
      </div>
      <div className={`${card} lg:col-span-2`}>
        <div className="mb-2 flex items-center justify-between"><div className="text-sm font-semibold">Réponse au client</div>{write && <button className={btnGhost} disabled={ai.isPending} onClick={() => ai.mutate()}><Sparkles className="h-4 w-4" />Brouillon IA</button>}</div>
        <textarea className={`${areaCls} min-h-[180px]`} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Le brouillon apparaît ici : relisez-le, complétez les [crochets], puis envoyez-le depuis la Messagerie." />
        {reply && <button className={`${btnGhost} mt-2`} onClick={() => copy(reply)}><Copy className="h-4 w-4" />Copier</button>}
      </div>
    </div>
  );
}

function Cancel({ d, onClose }) {
  const id = d.event.id;
  const [f, setF] = useState({ reason: "", when: "" });
  const [prev, setPrev] = useState(null);
  const p = useRm(() => send("post", `${R}/events/${id}/cancel`, f), setPrev);
  const go = useRm(() => send("post", `${R}/events/${id}/cancel`, { ...f, confirm: true }), (r) => { onClose(); if (r.manual_refund_due > 0) toast.warning(`Reste à rembourser hors ligne : ${money(r.manual_refund_due)}`); }, "Événement annulé");
  useEffect(() => { p.mutate(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal title="Annuler l'événement" onClose={onClose}>
      <div className="grid gap-3 sm:grid-cols-2"><L label="Motif"><Txt value={f.reason} onChange={(reason) => setF({ ...f, reason })} /></L><L label="Date d'annulation (défaut : aujourd'hui)"><Txt type="date" value={f.when} onChange={(when) => setF({ ...f, when })} /></L></div>
      <button className={`${btnGhost} mt-3`} onClick={() => p.mutate()}>Recalculer</button>
      {prev && <div className="mt-4 rounded-xl border border-border p-3 text-sm">
        <div>{prev.days_before} jours avant l'événement{prev.late ? " (délai court)" : ""}</div>
        <div>Encaissé : {money(prev.paid)} · retenu : <b>{money(prev.retained)}</b> · remboursé : <b>{money(prev.refund)}</b></div>
        {prev.extra_due > 0 && <div className="text-amber-700">Reste dû par le client : {money(prev.extra_due)}</div>}
        <p className="mt-2 text-xs text-muted-foreground">À la validation : l'espace est libéré et le remboursement par carte (Stripe) est déclenché si l'acompte a été payé en ligne. Aucun remboursement sans votre validation.</p>
      </div>}
      <button className={`${btn} mt-4 bg-red-600`} disabled={!prev || go.isPending} onClick={() => go.mutate()}>Confirmer l'annulation</button>
    </Modal>
  );
}
