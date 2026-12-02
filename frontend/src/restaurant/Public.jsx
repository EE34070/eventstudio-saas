import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { CUR, L, NumIn, Sel, Txt, areaCls, btn, btnGhost, card, fmtDay, money, pget, ppost, pub, tr } from "./core";

/* Pages publiques du module Restaurant : formulaire de demande, validation d'option, espace de préparation, choix des invités, avis. */

const T = {
  fr: { send: "Envoyer ma demande", sent: "Merci ! Votre demande est envoyée. Vous recevez un e-mail de confirmation.", from: "À partir de", ttc: "TTC", avail: "Espaces disponibles", none: "Aucun espace disponible à cette date pour ce nombre de personnes : envoyez quand même votre demande, nous vous proposerons une alternative.",
    closed: "L'établissement est fermé ce jour-là.", option: "Poser une option gratuite sur l'espace (après validation de votre e-mail)", date: "Date", alt: "Date alternative", slot: "Créneau", guests: "Nombre de personnes", type: "Type d'événement", budget: "Budget", pkg: "Formule", menu: "Menu",
    bev: "Boissons", diets: "Régimes", allergies: "Allergies (séparées par des virgules)", providers: "Prestataires souhaités", partners: "Nos prestataires partenaires (cochez ceux qui vous intéressent)", other: "Autres prestataires que vous prévoyez", message: "Message", first: "Prénom", last: "Nom", email: "E-mail", phone: "Téléphone", company: "Société", consent: "J'accepte que mes données soient utilisées pour traiter ma demande.", estimate: "Voir l'estimation",
    slots: { midi: "Midi", soir: "Soir", journee: "Journée", brunch: "Brunch" }, error: "Lien invalide ou expiré.", optionPending: "Pour confirmer l'option, cliquez sur le lien reçu par e-mail." },
  en: { send: "Send my request", sent: "Thank you! Your request has been sent. A confirmation e-mail is on its way.", from: "From", ttc: "incl. tax", avail: "Available spaces", none: "No space is available on this date for this number of guests: send your request anyway and we will suggest an alternative.",
    closed: "The venue is closed on that day.", option: "Hold the space as a free option (after confirming your e-mail)", date: "Date", alt: "Alternative date", slot: "Time", guests: "Number of guests", type: "Type of event", budget: "Budget", pkg: "Package", menu: "Menu",
    bev: "Drinks", diets: "Dietary needs", allergies: "Allergies (comma separated)", providers: "Suppliers you wish to bring", partners: "Our partner suppliers (tick those you are interested in)", other: "Other suppliers you plan to bring", message: "Message", first: "First name", last: "Last name", email: "E-mail", phone: "Phone", company: "Company", consent: "I agree that my data is used to process my request.", estimate: "See the estimate",
    slots: { midi: "Lunch", soir: "Evening", journee: "Full day", brunch: "Brunch" }, error: "Invalid or expired link.", optionPending: "To confirm the option, click the link you received by e-mail." },
};
const err = (e) => e?.response?.data?.detail?.message || (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : "Erreur");

function Shell({ color, title, logo, children }) {
  return (
    <div className="min-h-screen bg-[#f7f6f3] px-4 py-8">
      <div className="mx-auto max-w-2xl">
        <div className="mb-6 flex items-center gap-3">{logo && <img src={logo} alt="" className="h-12 w-12 rounded-full object-cover" />}<h1 className="text-2xl font-bold" style={{ color: color || "#1f2937" }}>{title}</h1></div>
        {children}
      </div>
    </div>
  );
}

function Turnstile({ siteKey, onToken }) {
  const ref = useRef();
  useEffect(() => {
    if (!siteKey) return;
    const render = () => window.turnstile?.render(ref.current, { sitekey: siteKey, callback: onToken });
    if (window.turnstile) { render(); return; }
    const s = document.createElement("script");
    s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js"; s.async = true; s.onload = render;
    document.head.appendChild(s);
  }, [siteKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return siteKey ? <div ref={ref} className="mt-3" /> : null;
}

export function FormPage() {
  const { token } = useParams();
  const [cfg, setCfg] = useState(null);
  const [fail, setFail] = useState(false);
  const [lang, setLang] = useState(navigator.language?.startsWith("en") ? "en" : "fr");
  const [f, setF] = useState({ date: "", alt_date: "", slot: "soir", guests: 20, event_type: "", package_id: "", menu_id: "", beverage_ids: [], diets: [], allergies: "", providers: "", partner_ids: [], message: "", budget: "", want_option: false,
    contact: { first_name: "", last_name: "", email: "", phone: "", company: "", language: "fr-FR" }, consent: false });
  const [est, setEst] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [ts, setTs] = useState("");
  useEffect(() => { pget(`/form/${token}`).then((c) => { setCfg(c); if (c.form.languages?.length === 1) setLang(c.form.languages[0]); }).catch(() => setFail(true)); }, [token]);
  const t = T[lang];
  const has = (k) => cfg?.form.fields.includes(k);
  const req = (k) => cfg?.form.required.includes(k);
  const body = () => ({ date: f.date, slot: f.slot, guests: Number(f.guests) || 1, package_id: f.package_id, menu_id: f.menu_id, beverage_ids: f.beverage_ids });
  useEffect(() => {
    if (!cfg || !f.date || !Number(f.guests)) return;
    const h = setTimeout(() => ppost(`/form/${token}/estimate`, body()).then(setEst).catch((e) => setMsg(err(e))), 400);
    return () => clearTimeout(h);
  }, [cfg, f.date, f.slot, f.guests, f.package_id, f.menu_id, f.beverage_ids.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  if (fail) return <Shell title=""><p>{t.error}</p></Shell>;
  if (!cfg) return <Shell title="…" />;
  const cur = cfg.establishment.currency;
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg("");
    try {
      const r = await ppost(`/form/${token}/submit`, { ...body(), event_type: f.event_type || "Autre", alt_date: f.alt_date, budget: f.budget ? Number(f.budget) : null, diets: f.diets, allergies: f.allergies, providers: f.providers, partner_ids: f.partner_ids, message: f.message,
        contact: { ...f.contact, language: lang === "en" ? "en-US" : "fr-FR" }, consent: f.consent, want_option: f.want_option, turnstile_token: ts });
      setDone(r);
    } catch (x) { setMsg(err(x)); } finally { setBusy(false); }
  };
  if (done) return <Shell title={cfg.establishment.name} color={cfg.establishment.color} logo={cfg.establishment.logo}><div className={card}><p>{t.sent}</p>{done.option_pending_email && <p className="mt-2 font-medium">{t.optionPending}</p>}</div></Shell>;
  const C = (k, v) => setF({ ...f, contact: { ...f.contact, [k]: v } });
  return (
    <Shell title={cfg.establishment.name} color={cfg.establishment.color} logo={cfg.establishment.logo}>
      {cfg.form.languages?.length > 1 && <div className="mb-3 flex gap-2 text-sm">{["fr", "en"].map((l) => <button key={l} className={lang === l ? "font-bold underline" : ""} onClick={() => setLang(l)}>{l.toUpperCase()}</button>)}</div>}
      {tr(cfg.form.intro, lang) && <p className="mb-4 whitespace-pre-line text-sm">{tr(cfg.form.intro, lang)}</p>}
      <form onSubmit={submit} className={`${card} space-y-3`}>
        <div className="grid gap-3 sm:grid-cols-2">
          {has("event_type") && <L label={t.type}><Sel value={f.event_type} onChange={(v) => setF({ ...f, event_type: v })} empty="—" options={cfg.event_types} /></L>}
          <L label={`${t.date} *`}><Txt type="date" required value={f.date} min={new Date().toISOString().slice(0, 10)} onChange={(v) => setF({ ...f, date: v })} /></L>
          {has("alt_date") && <L label={t.alt}><Txt type="date" value={f.alt_date} onChange={(v) => setF({ ...f, alt_date: v })} /></L>}
          {has("slot") && <L label={t.slot}><Sel value={f.slot} onChange={(v) => setF({ ...f, slot: v })} options={cfg.slots.map((s) => [s, t.slots[s]])} /></L>}
          <L label={`${t.guests} *`}><NumIn required value={f.guests} onChange={(v) => setF({ ...f, guests: v })} /></L>
          {has("budget") && <L label={`${t.budget}${req("budget") ? " *" : ""}`}><NumIn required={req("budget")} value={f.budget} onChange={(v) => setF({ ...f, budget: v })} /></L>}
          {has("package") && cfg.packages.length > 0 && <L label={t.pkg}><Sel value={f.package_id} onChange={(v) => setF({ ...f, package_id: v, menu_id: "" })} empty="—" options={cfg.packages.map((p) => [p.id, `${tr(p.name, lang)}${p.price != null ? ` — ${money(p.price, cur)} HT${p.pricing === "per_person" ? " / pers." : ""}` : ""}`])} /></L>}
          {has("menu") && !f.package_id && cfg.menus.length > 0 && <L label={t.menu}><Sel value={f.menu_id} onChange={(v) => setF({ ...f, menu_id: v })} empty="—" options={cfg.menus.map((m) => [m.id, `${tr(m.name, lang)}${m.price != null ? ` — ${money(m.price, cur)} HT` : ""}`])} /></L>}
        </div>
        {f.package_id && <p className="text-sm text-muted-foreground">{tr(cfg.packages.find((p) => p.id === f.package_id)?.visible_content, lang)}</p>}
        {has("beverages") && cfg.beverages.length > 0 && <L label={t.bev}><div className="flex flex-wrap gap-2">{cfg.beverages.map((b) => <label key={b.id} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.beverage_ids.includes(b.id)} onChange={(e) => setF({ ...f, beverage_ids: e.target.checked ? [...f.beverage_ids, b.id] : f.beverage_ids.filter((x) => x !== b.id) })} />{tr(b.name, lang)}</label>)}</div></L>}
        {est && (
          <div className="rounded-xl border border-border bg-white p-3 text-sm">
            {est.closed ? <p>{t.closed}</p> : !est.available.length ? <p>{t.none}</p> : <>
              <div className="font-medium">{t.avail} : {est.available.map((o) => tr(o.name, lang)).join(" · ")}</div>
              {est.estimate && <div className="mt-1 text-lg font-bold">{t.from} {Number(est.estimate.from_ttc).toLocaleString(lang === "en" ? "en-GB" : "fr-FR")} {CUR[est.estimate.currency]} {t.ttc}</div>}
              {est.estimate?.note && <div className="text-xs text-muted-foreground">{tr(est.estimate.note, lang)}</div>}
              {cfg.form.online_option && <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={f.want_option} onChange={(e) => setF({ ...f, want_option: e.target.checked })} />{t.option} ({cfg.form.option_days} j)</label>}
            </>}
          </div>
        )}
        {has("diets") && <L label={t.diets}><div className="flex flex-wrap gap-2">{cfg.diets.map((d) => <label key={d.key} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.diets.includes(d.key)} onChange={(e) => setF({ ...f, diets: e.target.checked ? [...f.diets, d.key] : f.diets.filter((x) => x !== d.key) })} />{d.label}</label>)}</div></L>}
        {has("allergies") && <L label={t.allergies}><Txt value={f.allergies} onChange={(v) => setF({ ...f, allergies: v })} /></L>}
        {cfg.partners?.length > 0 && (
          <div>
            <div className="mb-1.5 text-sm font-medium">{t.partners}</div>
            <div className="space-y-2">{cfg.partners.map((p) => (
              <label key={p.id} className="flex cursor-pointer gap-3 rounded-lg border border-border bg-white p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={f.partner_ids.includes(p.id)} onChange={(e) => setF({ ...f, partner_ids: e.target.checked ? [...f.partner_ids, p.id] : f.partner_ids.filter((x) => x !== p.id) })} />
                <span><span className="font-medium">{p.name}</span>{p.categories?.length > 0 && <span className="text-muted-foreground"> — {p.categories.join(", ")}</span>}
                  {tr(p.description, lang) && <span className="mt-0.5 block text-muted-foreground">{tr(p.description, lang)}</span>}</span>
              </label>
            ))}</div>
          </div>
        )}
        {has("providers") && <L label={cfg.partners?.length ? t.other : t.providers}><Txt value={f.providers} onChange={(v) => setF({ ...f, providers: v })} /></L>}
        {has("message") && <L label={t.message}><textarea className={areaCls} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></L>}
        <div className="grid gap-3 sm:grid-cols-2">
          <L label={`${t.first} *`}><Txt required value={f.contact.first_name} onChange={(v) => C("first_name", v)} /></L>
          <L label={t.last}><Txt value={f.contact.last_name} onChange={(v) => C("last_name", v)} /></L>
          <L label={`${t.email} *`}><Txt type="email" required value={f.contact.email} onChange={(v) => C("email", v)} /></L>
          <L label={t.phone}><Txt value={f.contact.phone} onChange={(v) => C("phone", v)} /></L>
          {has("company") && <L label={t.company}><Txt value={f.contact.company} onChange={(v) => C("company", v)} /></L>}
        </div>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" required checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />{t.consent}</label>
        <Turnstile siteKey={cfg.turnstile_site_key} onToken={setTs} />
        {msg && <p className="text-sm text-red-600">{msg}</p>}
        <button className={btn} disabled={busy || (cfg.turnstile_site_key && !ts)}>{t.send}</button>
      </form>
    </Shell>
  );
}

export function OptionPage() {
  const { token } = useParams();
  const [r, setR] = useState(null);
  useEffect(() => { ppost(`/option/${token}`).then(setR).catch(() => setR({ status: "error" })); }, [token]);
  const text = { option: `Votre option est posée jusqu'au ${r?.expires_at?.slice(0, 10)}. Nous revenons vers vous avec un devis. / Your option is held.`, already: "Votre option a déjà été prise en compte. / Already confirmed.",
    taken: "Désolé, l'espace vient d'être réservé : nous vous recontactons avec une alternative. / Sorry, the space has just been booked.", error: "Lien invalide ou expiré. / Invalid or expired link." }[r?.status] || "…";
  return <Shell title="Option"><div className={card}>{text}</div></Shell>;
}

export function PrepPage() {
  const { token } = useParams();
  const [sp] = useSearchParams();
  const [d, setD] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const [guests, setGuests] = useState([]);
  const [link, setLink] = useState("");
  const load = () => pget(`/prep/${token}`).then((x) => { setD(x); setF({ covers: x.covers_guaranteed || x.covers_estimated || "", allergies: x.allergies, diets: x.diets, corkage_bottles: x.corkage_bottles, cake_brought: x.cake_brought, service_time: x.service_time || "", notes_client: x.notes_client, providers_client: x.providers_client, print_title: x.print_title, menu_id: x.menus[0]?.id || "" }); }).catch(() => setD({ error: true }));
  const loadGuests = () => pget(`/prep/${token}/preorders`).then(setGuests).catch(() => {});
  useEffect(() => { load(); loadGuests(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Shell title="…" />;
  if (d.error) return <Shell title=""><p>Lien invalide ou expiré. / Invalid or expired link.</p></Shell>;
  const en = d.language === "en";
  const x = (fr, e) => (en ? e : fr);
  const save = async () => { setMsg(""); try { const r = await ppost(`/prep/${token}`, { ...f, covers: f.covers ? Number(f.covers) : null, corkage_bottles: Number(f.corkage_bottles) || 0 }); setD(r); setMsg(x("Enregistré, merci !", "Saved, thank you!")); } catch (e) { setMsg(err(e)); } };
  const pay = async (kind) => { try { const r = await ppost(`/prep/${token}/pay?kind=${kind}`); window.location.href = r.url; } catch (e) { setMsg(err(e)); } };
  const guestLink = async () => { try { const r = await ppost(`/prep/${token}/guests-link`); setLink(r.url); } catch (e) { setMsg(err(e)); } };
  const dl = async (p, name) => { const r = await pub.get(`/prep/${token}/${p}`, { responseType: "blob" }); const u = URL.createObjectURL(r.data); const a = document.createElement("a"); a.href = u; a.download = name; a.click(); };
  return (
    <Shell title={d.title} color={d.establishment.color} logo={d.establishment.logo}>
      <p className="mb-4 text-sm capitalize">{fmtDay(d.date, d.language)} · {d.establishment.name}</p>
      {sp.get("paid") === "1" && <div className={`${card} mb-4 border-emerald-300 bg-emerald-50`}>{x("Paiement reçu, merci ! La confirmation arrive par e-mail.", "Payment received, thank you! Confirmation is on its way.")}</div>}
      <div className={`${card} mb-4 space-y-2`}>
        <div className="font-semibold">{x("Devis et paiement", "Quote and payment")}</div>
        {d.quote ? <div className="text-sm">{d.quote.number} · {money(d.quote.total_ttc, d.currency)} TTC {d.quote.url && <a className="ml-2 underline" href={d.quote.url}>{x("Voir et signer le devis", "View and sign the quote")}</a>}</div> : <div className="text-sm">{x("Votre devis est en préparation.", "Your quote is being prepared.")}</div>}
        <div className="text-sm">{x("Déjà payé", "Paid")} : {money(d.paid, d.currency)}</div>
        {d.online_payment && d.deposit_due > 0 && <button className={btn} onClick={() => pay("deposit")}>{x("Payer l'acompte", "Pay the deposit")} ({money(d.deposit_due, d.currency)})</button>}
        {d.online_payment && d.deposit_due <= 0 && d.balance_due > 0 && d.paid > 0 && <button className={btn} onClick={() => pay("balance")}>{x("Payer le solde", "Pay the balance")} ({money(d.balance_due, d.currency)})</button>}
        <p className="text-xs text-muted-foreground">{x("Conditions d'annulation", "Cancellation policy")} : {d.cancellation_policy}</p>
      </div>
      <div className={`${card} mb-4 space-y-3`}>
        <div className="font-semibold">{x("Préparation", "Preparation")}</div>
        <div className="grid gap-3 sm:grid-cols-2">
          <L label={x(`Nombre définitif de convives (avant le ${d.guarantee_deadline})`, `Final number of guests (before ${d.guarantee_deadline})`)}><NumIn value={f.covers} onChange={(v) => setF({ ...f, covers: v })} /></L>
          <L label={x("Heure du service", "Service time")}><Txt type="time" value={f.service_time} onChange={(v) => setF({ ...f, service_time: v })} /></L>
          {d.menus.length > 0 && <L label="Menu"><Sel value={f.menu_id} onChange={(v) => setF({ ...f, menu_id: v })} options={d.menus.map((m) => [m.id, tr(m.name, d.language)])} /></L>}
          <L label={x("Bouteilles que vous apportez", "Bottles you bring")}><NumIn value={f.corkage_bottles} onChange={(v) => setF({ ...f, corkage_bottles: v })} /></L>
        </div>
        {d.locked && <p className="text-xs text-amber-700">{x("La date limite est passée : le nombre ne peut plus être réduit.", "The deadline has passed: the number can no longer be reduced.")}</p>}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.cake_brought} onChange={(e) => setF({ ...f, cake_brought: e.target.checked })} />{x("Nous apportons notre gâteau", "We bring our own cake")}</label>
        <div className="text-sm font-medium">{x("Allergies", "Allergies")}</div>
        {f.allergies.map((a, i) => <div key={i} className="grid grid-cols-[1fr_70px_80px_auto] gap-2"><Txt value={a.label} onChange={(v) => setF({ ...f, allergies: f.allergies.map((y, j) => (j === i ? { ...y, label: v } : y)) })} /><NumIn value={a.count} onChange={(v) => setF({ ...f, allergies: f.allergies.map((y, j) => (j === i ? { ...y, count: v } : y)) })} /><Txt placeholder="Table" value={a.table} onChange={(v) => setF({ ...f, allergies: f.allergies.map((y, j) => (j === i ? { ...y, table: v } : y)) })} /><button type="button" onClick={() => setF({ ...f, allergies: f.allergies.filter((_, j) => j !== i) })}>×</button></div>)}
        <button className={btnGhost} onClick={() => setF({ ...f, allergies: [...f.allergies, { label: "", count: 1, table: "" }] })}>{x("Ajouter une allergie", "Add an allergy")}</button>
        <L label={x("Déroulé souhaité, remarques", "Schedule, comments")}><textarea className={areaCls} value={f.notes_client} onChange={(e) => setF({ ...f, notes_client: e.target.value })} /></L>
        <L label={x("Vos prestataires (DJ, fleuriste, photographe…) et leurs coordonnées", "Your suppliers and their contact details")}><textarea className={areaCls} value={f.providers_client} onChange={(e) => setF({ ...f, providers_client: e.target.value })} /></L>
        <L label={x("Titre des menus imprimés (ex. « Les 40 ans de Julie »)", "Title of the printed menus")}><Txt value={f.print_title} onChange={(v) => setF({ ...f, print_title: v })} /></L>
        <button className={btn} onClick={save}>{x("Enregistrer", "Save")}</button>
        {msg && <p className="text-sm">{msg}</p>}
      </div>
      {d.menus.length > 0 && (
        <div className={`${card} space-y-3`}>
          <div className="font-semibold">{x("Choix des plats par vos invités", "Your guests' menu choices")}</div>
          <p className="text-sm">{guests.length} / {f.covers || d.covers_estimated} {x("invités ont répondu", "guests have replied")}</p>
          <button className={btnGhost} onClick={guestLink}>{x("Obtenir le lien à envoyer à vos invités", "Get the link for your guests")}</button>
          {link && <input className="h-10 w-full rounded-lg border border-border px-3 text-sm" readOnly value={link} onFocus={(e) => e.target.select()} />}
          {guests.length > 0 && <table className="w-full text-sm"><tbody>{guests.map((g) => <tr key={g.id} className="border-t border-border"><td className="py-1.5">{g.guest_name}</td><td>{g.choices.map((c) => c.dish).join(" · ")}</td>
            <td><input className="h-8 w-20 rounded border border-border px-2" defaultValue={g.table} placeholder="Table" onBlur={(e) => ppost(`/prep/${token}/preorders/${g.id}/table`, { table: e.target.value })} /></td></tr>)}</tbody></table>}
          <div className="flex flex-wrap gap-2">
            <button className={btnGhost} onClick={() => dl("menus.pdf", "menus.pdf")}>{x("Menus imprimés (PDF)", "Printed menus (PDF)")}</button>
            {guests.length > 0 && <button className={btnGhost} onClick={() => dl("place-cards.pdf", "marque-places.pdf")}>{x("Marque-places (PDF)", "Place cards (PDF)")}</button>}
            {guests.length > 0 && <button className={btnGhost} onClick={() => ppost(`/prep/${token}/close-preorders`).then(() => setMsg(x("Choix clôturés.", "Choices closed.")))}>{x("Clôturer les choix", "Close choices")}</button>}
          </div>
        </div>
      )}
    </Shell>
  );
}

export function GuestsPage() {
  const { token } = useParams();
  const [d, setD] = useState(null);
  const [f, setF] = useState({ guest_name: "", choices: {}, allergies: "" });
  const [done, setDone] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { pget(`/guests/${token}`).then(setD).catch((e) => setD({ error: err(e) })); }, [token]);
  if (!d) return <Shell title="…" />;
  if (d.error) return <Shell title=""><p>{d.error}</p></Shell>;
  const en = d.language === "en";
  const al = Object.fromEntries(d.allergens.map((a) => [a.key, en ? a.en : a.fr]));
  const submit = async (e) => {
    e.preventDefault(); setMsg("");
    try { const r = await ppost(`/guests/${token}`, { guest_name: f.guest_name, allergies: f.allergies, choices: Object.entries(f.choices).map(([course, dish_id]) => ({ course, dish_id })) }); setDone(r); } catch (x) { setMsg(err(x)); }
  };
  if (done) return <Shell title={d.title} color={d.color}><div className={card}>{en ? "Thank you, your choice has been saved." : "Merci, votre choix est enregistré."}{done.warnings?.length > 0 && <p className="mt-2 text-red-700">{done.warnings.join(" ; ")}</p>}</div></Shell>;
  return (
    <Shell title={d.title} color={d.color}>
      <p className="mb-4 text-sm capitalize">{fmtDay(d.date, d.language)} · {d.establishment}</p>
      <form onSubmit={submit} className={`${card} space-y-4`}>
        <L label={en ? "Your name" : "Votre nom"}><Txt required value={f.guest_name} onChange={(v) => setF({ ...f, guest_name: v })} /></L>
        {d.menus.map((m, mi) => m.courses.map((c, ci) => (
          <fieldset key={`${mi}-${ci}`}>
            <legend className="mb-1 text-sm font-semibold">{tr(c.name, d.language)}</legend>
            {c.dishes.map((x) => <label key={x.id} className="mb-1 flex items-start gap-2 text-sm"><input type="radio" name={`c${mi}-${ci}`} required={c.dishes.length > 1} checked={f.choices[tr(c.name, d.language)] === x.id} onChange={() => setF({ ...f, choices: { ...f.choices, [tr(c.name, d.language)]: x.id } })} />
              <span><b>{tr(x.name, d.language)}</b>{tr(x.description, d.language) && <span className="text-muted-foreground"> — {tr(x.description, d.language)}</span>}{x.allergens.length > 0 && <span className="block text-xs text-muted-foreground">{en ? "Allergens" : "Allergènes"} : {x.allergens.map((a) => al[a]).join(", ")}</span>}</span></label>)}
          </fieldset>
        )))}
        <L label={en ? "Allergies or dietary needs" : "Allergies ou régime particulier"}><Txt value={f.allergies} onChange={(v) => setF({ ...f, allergies: v })} /></L>
        {msg && <p className="text-sm text-red-600">{msg}</p>}
        <button className={btn}>{en ? "Send my choice" : "Envoyer mon choix"}</button>
        {d.deadline && <p className="text-xs text-muted-foreground">{en ? `Choices close on ${d.deadline}.` : `Choix possibles jusqu'au ${d.deadline}.`}</p>}
      </form>
    </Shell>
  );
}

export function SurveyPage() {
  const { token } = useParams();
  const [d, setD] = useState(null);
  const [f, setF] = useState({ score: 0, comment: "" });
  const [res, setRes] = useState(null);
  useEffect(() => { pget(`/survey/${token}`).then(setD).catch(() => setD({ error: true })); }, [token]);
  if (!d) return <Shell title="…" />;
  if (d.error) return <Shell title=""><p>Lien invalide ou expiré. / Invalid or expired link.</p></Shell>;
  const en = d.language === "en";
  if (d.done && !res) return <Shell title={d.establishment}><div className={card}>{en ? "Thank you, your feedback has already been recorded." : "Merci, votre avis est déjà enregistré."}</div></Shell>;
  if (res) return (
    <Shell title={d.establishment}><div className={card}>{en ? "Thank you for your feedback!" : "Merci pour votre retour !"}
      {res.review_url && <p className="mt-3">{en ? "Would you share it on Google? It helps us a lot." : "Accepteriez-vous de le partager sur Google ? Cela nous aide beaucoup."} <a className="underline" href={res.review_url} target="_blank" rel="noreferrer">{en ? "Leave a review" : "Laisser un avis"}</a></p>}</div></Shell>
  );
  return (
    <Shell title={d.establishment}>
      <div className={`${card} space-y-4`}>
        <p>{en ? `How was your event "${d.title}"?` : `Comment s'est passé votre événement « ${d.title} » ?`}</p>
        <div className="flex gap-2">{[1, 2, 3, 4, 5].map((n) => <button key={n} type="button" onClick={() => setF({ ...f, score: n })} className={`h-11 w-11 rounded-full border text-lg ${f.score >= n ? "border-amber-500 bg-amber-400 text-white" : "border-border"}`}>★</button>)}</div>
        <textarea className={areaCls} value={f.comment} onChange={(e) => setF({ ...f, comment: e.target.value })} placeholder={en ? "Comment (optional)" : "Commentaire (facultatif)"} />
        <button className={btn} disabled={!f.score} onClick={() => ppost(`/survey/${token}`, f).then(setRes)}>{en ? "Send" : "Envoyer"}</button>
      </div>
    </Shell>
  );
}
