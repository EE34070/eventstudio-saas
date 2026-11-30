import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Copy, Link2 } from "lucide-react";
import { Loading } from "@/components/common";
import { Check, Chips, I18nIn, KIND_LABEL, L, Modal, NumIn, R, Sel, Txt, areaCls, btn, btnGhost, card, copy, money, num, send, tr, useRm, useRq } from "./core";
import { Crud } from "./Carte";

const DAYS = [[0, "Lun"], [1, "Mar"], [2, "Mer"], [3, "Jeu"], [4, "Ven"], [5, "Sam"], [6, "Dim"]];

function EstEditor({ v, set }) {
  const pol = v.cancellation_policy || { tiers: [], late_hours: 72, late_due_pct: 100 };
  const sc = v.service_charge || { mode: "none", value: 0, label: "Frais de service" };
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Nom" className="sm:col-span-2"><Txt value={v.name} onChange={(name) => set({ ...v, name })} /></L>
        <L label="Pays / taxes"><Sel value={v.country} onChange={(country) => set({ ...v, country })} options={[["FR", "France (TVA)"], ["CA-QC", "Québec (TPS + TVQ)"]]} /></L>
        <L label="Adresse" className="sm:col-span-2"><Txt value={v.address} onChange={(address) => set({ ...v, address })} /></L>
        <L label="Ville"><Txt value={v.city} onChange={(city) => set({ ...v, city })} /></L>
        <L label="Téléphone"><Txt value={v.phone} onChange={(phone) => set({ ...v, phone })} /></L>
        <L label="E-mail"><Txt value={v.email} onChange={(email) => set({ ...v, email })} /></L>
        <L label="Langue par défaut"><Sel value={v.default_language} onChange={(default_language) => set({ ...v, default_language })} options={[["fr-FR", "Français"], ["en-US", "Anglais"]]} /></L>
      </div>
      <L label="Horaires d'ouverture"><textarea className={areaCls} value={v.opening_hours} onChange={(e) => set({ ...v, opening_hours: e.target.value })} /></L>
      <L label="Jours de fermeture hebdomadaire"><Chips options={DAYS.map(([k, l]) => [k, l])} value={v.closed_weekdays} onChange={(closed_weekdays) => set({ ...v, closed_weekdays })} /></L>
      <L label="Fermetures exceptionnelles (AAAA-MM-JJ, séparées par des virgules)"><Txt value={(v.closures || []).join(", ")} onChange={(t) => set({ ...v, closures: t.split(",").map((x) => x.trim()).filter((x) => /^\d{4}-\d{2}-\d{2}$/.test(x)) })} /></L>
      <div className="grid gap-3 sm:grid-cols-4">
        <L label="Acompte (%)"><NumIn value={v.deposit_pct} onChange={(p) => set({ ...v, deposit_pct: num(p) })} /></L>
        <L label="Nombre définitif à J-"><NumIn value={v.guarantee_deadline_days} onChange={(p) => set({ ...v, guarantee_deadline_days: num(p) })} /></L>
        <L label="Durée d'une option (jours)"><NumIn value={v.option_days} onChange={(p) => set({ ...v, option_days: Math.max(1, num(p)) })} /></L>
        <L label="Couleur (menus, pages client)"><input type="color" className="h-10 w-full rounded-lg border border-border" value={v.color || "#1f2937"} onChange={(e) => set({ ...v, color: e.target.value })} /></L>
      </div>
      <L label="Lien d'avis Google (envoyé aux clients satisfaits)"><Txt value={v.google_review_url} onChange={(google_review_url) => set({ ...v, google_review_url })} placeholder="https://g.page/r/…" /></L>
      <div className="text-sm font-semibold">Frais de service</div>
      <div className="grid gap-3 sm:grid-cols-4">
        <L label="Mode"><Sel value={sc.mode} onChange={(mode) => set({ ...v, service_charge: { ...sc, mode } })} options={[["none", "Aucun"], ["percent", "Pourcentage"], ["flat", "Montant"]]} /></L>
        <L label="Valeur"><NumIn value={sc.value} onChange={(p) => set({ ...v, service_charge: { ...sc, value: num(p) } })} /></L>
        <L label="Libellé"><Txt value={sc.label} onChange={(label) => set({ ...v, service_charge: { ...sc, label } })} /></L>
        <L label="Taxable"><Sel value={sc.taxable == null ? "" : String(sc.taxable)} onChange={(t) => set({ ...v, service_charge: { ...sc, taxable: t === "" ? null : t === "true" } })} options={[["", "Selon le pays"], ["true", "Oui"], ["false", "Non"]]} /></L>
      </div>
      <div className="text-sm font-semibold">Politique d'annulation</div>
      {pol.tiers.map((t, i) => (
        <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
          <L label="Plus de … jours avant"><NumIn value={t.days_before} onChange={(p) => set({ ...v, cancellation_policy: { ...pol, tiers: pol.tiers.map((x, j) => (j === i ? { ...x, days_before: num(p) } : x)) } })} /></L>
          <L label="Part de l'acompte retenue (%)"><NumIn value={t.retain_pct} onChange={(p) => set({ ...v, cancellation_policy: { ...pol, tiers: pol.tiers.map((x, j) => (j === i ? { ...x, retain_pct: num(p) } : x)) } })} /></L>
          <button className="pb-2 text-sm text-red-600" onClick={() => set({ ...v, cancellation_policy: { ...pol, tiers: pol.tiers.filter((_, j) => j !== i) } })}>×</button>
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-3">
        <button className={btnGhost} onClick={() => set({ ...v, cancellation_policy: { ...pol, tiers: [...pol.tiers, { days_before: 0, retain_pct: 100 }] } })}>Ajouter un palier</button>
        <L label="Moins de … heures avant"><NumIn value={pol.late_hours} onChange={(p) => set({ ...v, cancellation_policy: { ...pol, late_hours: num(p) } })} /></L>
        <L label="… % du montant garanti dû"><NumIn value={pol.late_due_pct} onChange={(p) => set({ ...v, cancellation_policy: { ...pol, late_due_pct: num(p) } })} /></L>
      </div>
    </div>
  );
}

function SpaceEditor({ v, set }) {
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const { data: spaces = [] } = useRq(["spaces"], `${R}/catalog/spaces`);
  const cap = v.capacities || {};
  const pr = v.pricing || {};
  const rules = v.slot_rules || [];
  const setRule = (i, patch) => set({ ...v, slot_rules: rules.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  const priceFields = (p, on) => (
    <>
      <L label="Privatisation"><Sel value={p.hire_mode || "none"} onChange={(hire_mode) => on({ hire_mode })} options={[["none", "Aucune"], ["flat", "Forfait"], ["hourly", "À l'heure"]]} /></L>
      <L label="Prix HT"><NumIn value={p.hire_price} onChange={(x) => on({ hire_price: num(x) })} /></L>
      <L label="Minimum de dépense"><Sel value={p.min_spend_mode || "none"} onChange={(min_spend_mode) => on({ min_spend_mode })} options={[["none", "Aucun"], ["amount", "Montant"], ["per_cover", "Par couvert"]]} /></L>
      <L label="Montant HT"><NumIn value={p.min_spend} onChange={(x) => on({ min_spend: num(x) })} /></L>
      <L label="Couverts minimum"><NumIn value={p.min_covers} onChange={(x) => on({ min_covers: num(x) })} /></L>
    </>
  );
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Établissement"><Sel value={v.establishment_id} onChange={(establishment_id) => set({ ...v, establishment_id })} options={ests.map((e) => [e.id, e.name])} /></L>
        <L label="Type"><Sel value={v.kind} onChange={(kind) => set({ ...v, kind })} options={Object.entries(KIND_LABEL)} /></L>
        <L label="Surface (m²)"><NumIn value={v.area_m2} onChange={(p) => set({ ...v, area_m2: num(p) })} /></L>
      </div>
      <L label="Nom (FR / EN)"><I18nIn value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <L label="Description (FR / EN)"><I18nIn area value={v.description} onChange={(description) => set({ ...v, description })} /></L>
      {v.kind === "guest_room_block" ? <div className="rounded-lg bg-secondary p-3 text-sm">Bloc de chambres (hôtels) : modèle disponible, écrans prévus en V2.</div> : (
        <>
          <div className="text-sm font-semibold">Capacités par configuration</div>
          <div className="grid gap-3 sm:grid-cols-5">{[["seated", "Assis"], ["banquet", "Banquet"], ["standing", "Cocktail"], ["theatre", "Théâtre"], ["u_shape", "En U"]].map(([k, l]) => <L key={k} label={l}><NumIn value={cap[k]} onChange={(p) => set({ ...v, capacities: { ...cap, [k]: num(p) } })} /></L>)}</div>
          <L label="Combinable avec"><Chips options={spaces.filter((s) => s.id !== v.id && s.establishment_id === v.establishment_id).map((s) => [s.id, tr(s.name)])} value={v.combinable_with} onChange={(combinable_with) => set({ ...v, combinable_with })} /></L>
          <L label="Équipements (séparés par des virgules)"><Txt value={(v.amenities || []).join(", ")} onChange={(t) => set({ ...v, amenities: t.split(",").map((x) => x.trim()).filter(Boolean) })} /></L>
          <L label="Photos (URL, une par ligne)"><textarea className={areaCls} value={(v.photos || []).join("\n")} onChange={(e) => set({ ...v, photos: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) })} /></L>
          <Check label="Intérieur" checked={v.indoor} onChange={(indoor) => set({ ...v, indoor })} />
          <div className="text-sm font-semibold">Conditions par défaut</div>
          <div className="grid gap-3 sm:grid-cols-5">{priceFields(pr, (patch) => set({ ...v, pricing: { ...pr, ...patch } }))}</div>
          <div className="text-sm font-semibold">Conditions par créneau (ex. samedi soir)</div>
          {rules.map((r, i) => (
            <div key={i} className="rounded-xl border border-border p-3">
              <div className="mb-2 flex flex-wrap items-center gap-3"><Sel value={r.slot} onChange={(slot) => setRule(i, { slot })} options={[["all", "Tous créneaux"], ["midi", "Midi"], ["soir", "Soir"], ["journee", "Journée"], ["brunch", "Brunch"]]} style={{ width: 160 }} />
                <Chips options={DAYS} value={r.weekdays || []} onChange={(weekdays) => setRule(i, { weekdays })} /><button className="text-sm text-red-600" onClick={() => set({ ...v, slot_rules: rules.filter((_, j) => j !== i) })}>Retirer</button></div>
              <div className="grid gap-3 sm:grid-cols-5">{priceFields(r, (patch) => setRule(i, patch))}</div>
            </div>
          ))}
          <button className={btnGhost} onClick={() => set({ ...v, slot_rules: [...rules, { slot: "soir", weekdays: [5], hire_mode: "none", min_spend_mode: "amount", min_spend: 0 }] })}>Ajouter une règle de créneau</button>
        </>
      )}
    </div>
  );
}

export function Establishments({ meta }) {
  return (
    <div className="space-y-8">
      <div className={card}>
        <Crud kind="establishments" meta={meta} title="Établissements : coordonnées, taxes du pays, acompte, politique d'annulation, frais de service."
          empty={{ name: "", address: "", city: "", country: "FR", phone: "", email: "", opening_hours: "", closed_weekdays: [], closures: [], default_language: "fr-FR", service_charge: { mode: "none", value: 0, label: "Frais de service" }, cancellation_policy: meta.default_cancellation, deposit_pct: 30, guarantee_deadline_days: 7, option_days: 3, google_review_url: "", color: "#1f2937" }}
          columns={[["Établissement", (r) => <span className="font-medium">{r.name}</span>], ["Ville", (r) => r.city], ["Taxes", (r) => (r.country === "CA-QC" ? "TPS + TVQ" : "TVA")], ["Acompte", (r) => `${r.deposit_pct} %`]]}
          Editor={EstEditor} />
      </div>
      <div className={card}>
        <Crud kind="spaces" meta={meta} title="Espaces : salles, terrasse, jardin, privatisation totale ; capacités, combinaisons, prix et minimum de dépense par créneau."
          empty={{ establishment_id: "", kind: "room", name: { fr: "", en: "" }, description: { fr: "", en: "" }, capacities: { seated: 0, banquet: 0, standing: 0, theatre: 0, u_shape: 0 }, area_m2: 0, indoor: true, amenities: [], combinable_with: [], photos: [], pricing: { hire_mode: "none", hire_price: 0, min_spend_mode: "none", min_spend: 0, min_covers: 0 }, slot_rules: [], active: true, order: 0 }}
          columns={[["Espace", (r) => <span className="font-medium">{tr(r.name)}</span>], ["Type", (r) => KIND_LABEL[r.kind]], ["Assis / cocktail", (r) => `${r.capacities?.seated || 0} / ${r.capacities?.standing || 0}`],
            ["Privatisation", (r) => (r.pricing?.hire_mode !== "none" ? money(r.pricing?.hire_price) : "—")], ["Règles", (r) => (r.slot_rules || []).length]]}
          Editor={SpaceEditor} />
      </div>
    </div>
  );
}

function FormEditor({ v, set }) {
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  const FIELDS = [["event_type", "Type d'événement"], ["date", "Date"], ["alt_date", "Date alternative"], ["slot", "Créneau"], ["guests", "Nombre d'invités"], ["budget", "Budget"], ["space", "Espace souhaité"], ["package", "Formule"], ["menu", "Menu"], ["beverages", "Boissons"], ["diets", "Régimes"], ["allergies", "Allergies"], ["providers", "Prestataires souhaités"], ["message", "Message"], ["company", "Société"]];
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <L label="Établissement"><Sel value={v.establishment_id} onChange={(establishment_id) => set({ ...v, establishment_id })} options={ests.map((e) => [e.id, e.name])} /></L>
        <L label="Nom"><Txt value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      </div>
      <L label="Texte d'introduction (FR / EN)"><I18nIn area value={v.intro} onChange={(intro) => set({ ...v, intro })} /></L>
      <L label="Champs affichés"><Chips options={FIELDS} value={v.fields} onChange={(fields) => set({ ...v, fields })} /></L>
      <L label="Champs obligatoires"><Chips options={FIELDS.filter(([k]) => v.fields.includes(k))} value={v.required} onChange={(required) => set({ ...v, required })} /></L>
      <Check label="Afficher l'estimation de prix (« à partir de … € TTC »)" checked={v.show_prices} onChange={(show_prices) => set({ ...v, show_prices })} />
      <L label="Mention sous l'estimation (FR / EN)"><I18nIn value={v.estimate_note} onChange={(estimate_note) => set({ ...v, estimate_note })} /></L>
      <Check label="Permettre au client de poser une option en ligne (après validation de son e-mail)" checked={v.online_option} onChange={(online_option) => set({ ...v, online_option })} />
      {v.online_option && <div className="grid gap-3 sm:grid-cols-2"><L label="Durée de l'option (jours)"><NumIn value={v.option_days} onChange={(p) => set({ ...v, option_days: Math.max(1, num(p)) })} /></L><L label="Options en ligne maximum par jour"><NumIn value={v.max_options_per_day} onChange={(p) => set({ ...v, max_options_per_day: Math.max(1, num(p)) })} /></L></div>}
      <Check label="Formulaire actif" checked={v.active} onChange={(active) => set({ ...v, active })} />
    </div>
  );
}

function FormLink({ form }) {
  const [res, setRes] = useState(null);
  const gen = useRm(() => send("post", `${R}/forms/${form.id}/link`), setRes);
  return (
    <>
      <button className={btnGhost} onClick={() => gen.mutate()}><Link2 className="h-4 w-4" />{form.has_link ? "Nouveau lien" : "Créer le lien"}</button>
      {res && (
        <Modal title="Lien public du formulaire" onClose={() => setRes(null)}>
          <p className="mb-2 text-sm text-muted-foreground">L'ancien lien ne fonctionne plus. Partagez celui-ci ou intégrez le formulaire à votre site.</p>
          <L label="Lien"><div className="flex gap-2"><input className="h-10 w-full rounded-lg border border-border px-3 text-sm" readOnly value={res.url} /><button className={btnGhost} onClick={() => copy(res.url)}><Copy className="h-4 w-4" /></button></div></L>
          <L label="Code d'intégration (iframe)" className="mt-3"><div className="flex gap-2"><textarea className={areaCls} readOnly value={res.iframe} /><button className={btnGhost} onClick={() => copy(res.iframe)}><Copy className="h-4 w-4" /></button></div></L>
          <div className="mt-4 flex items-center gap-4"><QRCodeSVG value={res.url} size={140} /><span className="text-sm text-muted-foreground">QR code à imprimer (carte, chevalet, vitrine).</span></div>
          {!res.turnstile_site_key && <p className="mt-3 text-xs text-amber-700">Anti-spam Cloudflare Turnstile non configuré sur le serveur (TURNSTILE_SITE_KEY / TURNSTILE_SECRET_KEY) : obligatoire en production.</p>}
        </Modal>
      )}
    </>
  );
}

export function Forms() {
  const { data = [] } = useRq(["forms"], `${R}/catalog/forms`);
  return (
    <div className="space-y-4">
      <Crud kind="forms" title="Formulaire public de demande, avec estimation instantanée et option en ligne. Les demandes arrivent dans Événements."
        empty={{ establishment_id: "", name: "Demande d'événement", fields: ["event_type", "date", "alt_date", "slot", "guests", "budget", "space", "package", "menu", "beverages", "diets", "allergies", "message", "company"], required: ["date", "guests"], intro: { fr: "", en: "" }, show_prices: true, estimate_note: { fr: "Estimation indicative, devis définitif sous 24 h.", en: "Indicative estimate, final quote within 24 hours." }, online_option: false, option_days: 3, max_options_per_day: 3, languages: ["fr", "en"], active: true }}
        columns={[["Formulaire", (r) => <span className="font-medium">{r.name}</span>], ["Prix affichés", (r) => (r.show_prices ? "Oui" : "Non")], ["Option en ligne", (r) => (r.online_option ? `Oui (${r.option_days} j)` : "Non")]]}
        Editor={FormEditor} />
      {data.length > 0 && <div className={card}><div className="mb-2 text-sm font-semibold">Liens publics</div><div className="space-y-2">{data.map((f) => <div key={f.id} className="flex items-center justify-between gap-2 text-sm"><span>{f.name}</span><FormLink form={f} /></div>)}</div></div>}
    </div>
  );
}

export function Settings({ meta }) {
  const { data: s } = useRq(["settings"], `${R}/settings`);
  const { data: stripe } = useRq(["stripe"], `${R}/stripe`, { retry: false });
  const [f, setF] = useState(null);
  useEffect(() => { if (s) setF(structuredClone(s)); }, [s]);
  const save = useRm(() => send("put", `${R}/settings`, f), null, "Réglages enregistrés");
  const connect = useRm(() => send("post", `${R}/stripe/connect`), (r) => { window.location.href = r.url; });
  if (!f) return <Loading />;
  const ratios = f.ratios || meta.default_ratios;
  const SERV = { seated: "Assis", banquet: "Banquet", standing: "Cocktail" };
  return (
    <div className="space-y-6">
      <div className={card}>
        <div className="mb-2 font-semibold">Paiement en ligne (Stripe)</div>
        <p className="mb-3 text-sm text-muted-foreground">Vos clients paient l'acompte et le solde par carte depuis leur espace. L'argent est versé directement sur le compte Stripe de votre société.</p>
        {!meta.stripe_configured ? <div className="text-sm text-amber-700">Paiement en ligne non configuré sur le serveur.</div> : stripe?.connected ? <div className="text-sm text-emerald-700">Compte Stripe connecté ({stripe.account_id}).</div> :
          <button className={btn} onClick={() => connect.mutate()}>{stripe?.account_id ? "Terminer la connexion Stripe" : "Connecter mon compte Stripe"}</button>}
      </div>
      <div className={card}>
        <div className="mb-2 font-semibold">Brigade : couverts par personne affectée</div>
        <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="p-2 text-left">Poste</th>{Object.keys(SERV).map((k) => <th key={k} className="p-2 text-left">{SERV[k]}</th>)}<th className="p-2 text-left">Coût horaire chargé</th></tr></thead>
          <tbody>{Object.entries(meta.staff_roles).filter(([r]) => r !== "chef").map(([r, label]) => (
            <tr key={r} className="border-t border-border"><td className="p-2">{label}</td>
              {Object.keys(SERV).map((k) => <td key={k} className="p-2"><NumIn value={ratios[k]?.[r] ?? ""} onChange={(x) => setF({ ...f, ratios: { ...ratios, [k]: { ...(ratios[k] || {}), [r]: num(x) } } })} /></td>)}
              <td className="p-2"><NumIn value={f.hourly_costs?.[r] ?? ""} onChange={(x) => setF({ ...f, hourly_costs: { ...(f.hourly_costs || {}), [r]: num(x) } })} /></td></tr>
          ))}</tbody></table></div>
        <p className="mt-2 text-xs text-muted-foreground">0 ou vide : poste non requis. Un chef est toujours prévu.</p>
      </div>
      <div className={card}>
        <div className="mb-2 font-semibold">Relances automatiques</div>
        {Object.entries(meta.reminder_kinds).map(([k, d]) => {
          const r = f.reminders?.[k] || { enabled: true, offsets: d.offsets };
          return (
            <div key={k} className="grid items-center gap-2 border-t border-border py-2 sm:grid-cols-[1fr_200px]">
              <Check label={d.label} checked={r.enabled !== false} onChange={(enabled) => setF({ ...f, reminders: { ...(f.reminders || {}), [k]: { ...r, enabled } } })} />
              <L label="Jours (négatif = avant l'événement)"><Txt value={(r.offsets || d.offsets).join(", ")} onChange={(t) => setF({ ...f, reminders: { ...(f.reminders || {}), [k]: { ...r, offsets: t.split(",").map((x) => parseInt(x, 10)).filter((x) => !Number.isNaN(x)) } } })} /></L>
            </div>
          );
        })}
      </div>
      <div className={card}>
        <div className="mb-2 font-semibold">Coût matière</div>
        <L label="Alerte au-delà de (%)"><NumIn value={f.food_cost_alert} onChange={(x) => setF({ ...f, food_cost_alert: num(x) })} /></L>
      </div>
      <div className={card}>
        <div className="mb-2 font-semibold">Taux de taxes</div>
        <p className="mb-2 text-sm text-muted-foreground">Taux par défaut ; à valider avec votre expert-comptable. Modifiez un taux seulement si votre situation diffère.</p>
        {Object.entries(meta.tax_profiles).map(([pk, p]) => (
          <div key={pk} className="mb-3">
            <div className="text-sm font-medium">{p.label}</div>
            <div className="grid gap-2 sm:grid-cols-3">{Object.entries(p.rates).map(([cat, comps]) => Object.entries(comps).map(([comp, rate]) => (
              <L key={cat + comp} label={`${cat} · ${comp.toUpperCase()}`}><NumIn value={f.tax_overrides?.[pk]?.[cat]?.[comp] ?? rate} onChange={(x) => setF({ ...f, tax_overrides: { ...(f.tax_overrides || {}), [pk]: { ...(f.tax_overrides?.[pk] || {}), [cat]: { ...(f.tax_overrides?.[pk]?.[cat] || {}), [comp]: num(x) } } } })} /></L>
            )))}</div>
          </div>
        ))}
      </div>
      <button className={btn} disabled={save.isPending} onClick={() => save.mutate()}>Enregistrer les réglages</button>
    </div>
  );
}
