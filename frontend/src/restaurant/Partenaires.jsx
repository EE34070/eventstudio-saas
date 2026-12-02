import { useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, UserPlus } from "lucide-react";
import { useMe } from "@/context/MeContext";
import { Check, Chips, I18nIn, L, Modal, NumIn, Pill, R, Sel, Txt, areaCls, btn, btnGhost, num, send, useRm, useRq } from "./core";
import { Crud } from "./Carte";

/* Prestataires sélectionnés : les partenaires du restaurant (DJ, fleuriste, photographe…), choisis dans la base Prestataires,
   proposés aux clients sur le formulaire et rattachés aux événements. */

const EMPTY = { provider_id: "", establishment_ids: [], description: { fr: "", en: "" }, conditions: "", commission_percent: 0, show_public: true, active: true, order: 0 };

function QuickProvider({ onClose, onCreated }) {
  const { data: cats = [] } = useRq(["provider-categories"], "/provider-categories", { retry: false });
  const [f, setF] = useState({ company: "", email: "", phone: "", website: "", category: "" });
  const save = useRm(() => send("post", "/providers", { company: f.company, email: f.email, phone: f.phone, website: f.website, categories: [f.category || cats[0]?.key] }),
    (p) => { onCreated(p); onClose(); }, "Prestataire créé");
  return (
    <Modal title="Nouveau prestataire" onClose={onClose}>
      <div className="grid gap-3 sm:grid-cols-2">
        <L label="Nom / société"><Txt value={f.company} onChange={(company) => setF({ ...f, company })} /></L>
        <L label="Métier"><Sel value={f.category} onChange={(category) => setF({ ...f, category })} options={cats.map((c) => [c.key, c.label])} /></L>
        <L label="E-mail"><Txt value={f.email} onChange={(email) => setF({ ...f, email })} /></L>
        <L label="Téléphone"><Txt value={f.phone} onChange={(phone) => setF({ ...f, phone })} /></L>
        <L label="Site web" className="sm:col-span-2"><Txt value={f.website} onChange={(website) => setF({ ...f, website })} /></L>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">La fiche complète (tarifs, documents, disponibilités) se gère dans le module Prestataires.</p>
      <div className="mt-4 flex gap-2"><button className={btn} disabled={!f.company.trim() || save.isPending} onClick={() => save.mutate()}>Créer</button><button className={btnGhost} onClick={onClose}>Annuler</button></div>
    </Modal>
  );
}

function PartnerEditor({ v, set }) {
  const { data: providers = [], isError, refetch } = useRq(["providers"], "/providers", { retry: false });
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const [quick, setQuick] = useState(false);
  return (
    <div className="grid gap-3">
      {isError ? <div className="text-sm text-amber-700">Votre profil n'a pas accès à la base Prestataires : demandez à un administrateur.</div> : (
        <div className="grid items-end gap-2 sm:grid-cols-[1fr_auto]">
          <L label="Prestataire"><Sel value={v.provider_id} onChange={(provider_id) => set({ ...v, provider_id })} empty="Choisir dans la base Prestataires…"
            options={providers.map((p) => [p.id, `${p.display_name}${p.categories?.length ? ` — ${p.categories.join(", ")}` : ""}`])} /></L>
          <button type="button" className={btnGhost} onClick={() => setQuick(true)}><UserPlus className="h-4 w-4" />Nouveau</button>
        </div>
      )}
      <L label="Établissements (aucun = tous)"><Chips options={ests.map((e) => [e.id, e.name])} value={v.establishment_ids} onChange={(establishment_ids) => set({ ...v, establishment_ids })} /></L>
      <L label="Présentation au client (FR / EN)"><I18nIn area value={v.description} onChange={(description) => set({ ...v, description })} /></L>
      <L label="Conditions internes (accès, horaires de livraison, contraintes…)"><textarea className={areaCls} value={v.conditions} onChange={(e) => set({ ...v, conditions: e.target.value })} /></L>
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Commission (%)"><NumIn value={v.commission_percent} onChange={(x) => set({ ...v, commission_percent: num(x) })} /></L>
        <L label="Ordre d'affichage"><NumIn value={v.order} onChange={(x) => set({ ...v, order: Math.round(num(x)) })} /></L>
      </div>
      <Check label="Proposer aux clients (formulaire de demande)" checked={v.show_public} onChange={(show_public) => set({ ...v, show_public })} />
      <Check label="Actif" checked={v.active} onChange={(active) => set({ ...v, active })} />
      {quick && <QuickProvider onClose={() => setQuick(false)} onCreated={(p) => { refetch(); set({ ...v, provider_id: p.id }); }} />}
    </div>
  );
}

export default function Partners() {
  const { can } = useMe();
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const estName = (ids) => (!ids?.length ? "Tous" : ids.map((i) => ests.find((e) => e.id === i)?.name).filter(Boolean).join(", "));
  return (
    <Crud kind="partners" empty={EMPTY} Editor={PartnerEditor}
      title="Vos prestataires partenaires : proposés aux clients sur le formulaire de demande, puis rattachés aux événements (fiche de fonction comprise)."
      toolbar={can("providers:manage") && <Link className={btnGhost} to="/prestataires"><ExternalLink className="h-4 w-4" />Base Prestataires</Link>}
      columns={[
        ["Prestataire", (r) => <span className="font-medium">{r.name}{r.missing && <span className="ml-2 text-xs text-red-600">fiche supprimée</span>}</span>],
        ["Métiers", (r) => r.categories?.join(", ") || "—"],
        ["Contact", (r) => <span className="text-muted-foreground">{[r.phone, r.email].filter(Boolean).join(" · ") || "—"}</span>],
        ["Établissements", (r) => estName(r.establishment_ids)],
        ["Commission", (r) => (r.commission_percent ? `${r.commission_percent} %` : "—")],
        ["Statut", (r) => (!r.active ? <Pill>Inactif</Pill> : r.show_public ? <Pill tone="ok">Proposé aux clients</Pill> : <Pill>Interne</Pill>)],
      ]} />
  );
}

export const PARTNER_STATUS = { propose: "Proposé", choisi_client: "Choisi par le client", confirme: "Confirmé", annule: "Annulé" };

/* Bloc de la page événement : prestataires sélectionnés rattachés à l'événement. */
export function EventPartners({ value = [], onChange, establishmentId, write }) {
  const { data: all = [] } = useRq(["partners"], `${R}/catalog/partners`);
  const avail = all.filter((p) => p.active && !p.missing && (!p.establishment_ids?.length || p.establishment_ids.includes(establishmentId)));
  const byId = Object.fromEntries(all.map((p) => [p.id, p]));
  const free = avail.filter((p) => !value.some((x) => x.partner_id === p.id));
  const upd = (i, patch) => onChange(value.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <div>
      <div className="text-sm font-semibold">Prestataires sélectionnés</div>
      {!value.length && <div className="mt-1 text-sm text-muted-foreground">Aucun prestataire rattaché.</div>}
      {value.map((x, i) => {
        const p = byId[x.partner_id];
        return (
          <div key={x.partner_id} className="mt-2 grid items-center gap-2 rounded-lg border border-border p-2 sm:grid-cols-[1.4fr_160px_100px_1fr_auto]">
            <div className="text-sm"><div className="font-medium">{p?.name || "Prestataire retiré de la sélection"}</div><div className="text-xs text-muted-foreground">{[p?.categories?.join(", "), p?.phone].filter(Boolean).join(" · ")}</div></div>
            <Sel value={x.status} onChange={(status) => upd(i, { status })} options={Object.entries(PARTNER_STATUS)} disabled={!write} />
            <Txt placeholder="Arrivée hh:mm" value={x.arrival} onChange={(arrival) => upd(i, { arrival })} disabled={!write} />
            <Txt placeholder="Note (montage, besoins…)" value={x.note} onChange={(note) => upd(i, { note })} disabled={!write} />
            {write && <button className="text-sm text-red-600" onClick={() => onChange(value.filter((_, j) => j !== i))}>×</button>}
          </div>
        );
      })}
      {write && (free.length ? (
        <div className="mt-2 max-w-sm"><Sel value="" empty="Ajouter un prestataire…" onChange={(id) => id && onChange([...value, { partner_id: id, status: "propose", arrival: "", note: "" }])}
          options={free.map((p) => [p.id, `${p.name}${p.categories?.length ? ` — ${p.categories.join(", ")}` : ""}`])} /></div>
      ) : !all.length && <div className="mt-2 text-xs text-muted-foreground">Ajoutez d'abord vos partenaires dans l'onglet « Prestataires sélectionnés ».</div>)}
      {value.length > 0 && <div className="mt-1 text-xs text-muted-foreground">Repris sur la fiche de fonction (PDF).</div>}
    </div>
  );
}
