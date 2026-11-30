import { useRef, useState } from "react";
import { Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";
import { Loading } from "@/components/common";
import { useMe } from "@/context/MeContext";
import { CAT_LABEL, Check, Chips, I18nIn, L, Modal, NumIn, Pill, R, Sel, TAX_LABEL, Txt, UNIT_LABEL, btn, btnGhost, card, money, num, send, tr, useRm, useRq } from "./core";

const SUBS = [["dishes", "Plats"], ["menus", "Menus"], ["packages", "Formules"], ["extras", "Forfaits boissons & options"], ["fees", "Frais du restaurant"]];

export default function Carte({ meta }) {
  const [sub, setSub] = useState("dishes");
  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-1.5">{SUBS.map(([k, l]) => <button key={k} className={sub === k ? btn : btnGhost} onClick={() => setSub(k)}>{l}</button>)}</div>
      {sub === "dishes" && <Dishes meta={meta} />}
      {sub === "menus" && <Menus meta={meta} />}
      {sub === "packages" && <Packages />}
      {sub === "extras" && <Extras />}
      {sub === "fees" && <Fees meta={meta} />}
    </div>
  );
}

/** Liste + éditeur générique d'une collection du catalogue Restaurant. */
export function Crud({ kind, empty, columns, Editor, toolbar, meta, title }) {
  const { can } = useMe();
  const { data = [], isLoading } = useRq([kind], `${R}/catalog/${kind}`);
  const [edit, setEdit] = useState(null);
  const save = useRm((d) => (d.id ? send("put", `${R}/catalog/${kind}/${d.id}`, d) : send("post", `${R}/catalog/${kind}`, d)), () => setEdit(null), "Enregistré");
  const del = useRm((id) => send("delete", `${R}/catalog/${kind}/${id}`), null, "Supprimé");
  const w = can("events:write");
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm text-muted-foreground">{title}</div>
        <div className="flex gap-2">{toolbar}{w && <button className={btn} onClick={() => setEdit(structuredClone(empty))}><Plus className="h-4 w-4" />Ajouter</button>}</div>
      </div>
      {isLoading ? <Loading /> : !data.length ? <div className="text-sm text-muted-foreground">Rien pour l'instant.</div> : (
        <div className="overflow-x-auto rounded-2xl border border-border">
          <table className="w-full text-sm">
            <thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr>{columns.map(([h]) => <th key={h} className="p-3">{h}</th>)}<th /></tr></thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className="border-t border-border hover:bg-accent/40">
                  {columns.map(([h, f]) => <td key={h} className="cursor-pointer p-3" onClick={() => w && setEdit(structuredClone(r))}>{f(r)}</td>)}
                  <td className="p-3 text-right">{w && <button title="Supprimer" onClick={() => del.mutate(r.id)}><Trash2 className="h-4 w-4 text-muted-foreground" /></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {edit && <Modal title={edit.id ? "Modifier" : "Ajouter"} onClose={() => setEdit(null)} wide><Editor v={edit} set={setEdit} meta={meta} />
        <div className="mt-5 flex gap-2"><button className={btn} disabled={save.isPending} onClick={() => save.mutate(edit)}>Enregistrer</button><button className={btnGhost} onClick={() => setEdit(null)}>Annuler</button></div></Modal>}
    </div>
  );
}

const allergenOpts = (meta) => meta.allergens.map((a) => [a.key, a.fr]);

function DishEditor({ v, set, meta }) {
  return (
    <div className="grid gap-3">
      <L label="Nom (FR / EN)"><I18nIn value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Catégorie"><Sel value={v.category} onChange={(category) => set({ ...v, category })} options={Object.entries(CAT_LABEL)} /></L>
        <L label="Catégorie fiscale"><Sel value={v.tax_category} onChange={(tax_category) => set({ ...v, tax_category })} options={[["food", TAX_LABEL.food], ["soft_drink", TAX_LABEL.soft_drink], ["alcohol", TAX_LABEL.alcohol]]} /></L>
        <L label="Prix à la carte HT (facultatif)"><NumIn value={v.price} onChange={(p) => set({ ...v, price: num(p) })} /></L>
      </div>
      <L label="Description (FR / EN)"><I18nIn area value={v.description} onChange={(description) => set({ ...v, description })} /></L>
      <L label="Allergènes (règlement INCO)"><Chips options={allergenOpts(meta)} value={v.allergens} onChange={(allergens) => set({ ...v, allergens })} /></L>
      {v.derived_allergens?.length > 0 && <div className="text-xs text-muted-foreground">D'après la fiche technique : {v.derived_allergens.map((a) => meta.allergens.find((x) => x.key === a)?.fr).join(", ")}</div>}
      <L label="Régimes compatibles"><Chips options={meta.diets.map((d) => [d.key, d.label])} value={v.diets} onChange={(diets) => set({ ...v, diets })} /></L>
      <Check label="Actif" checked={v.active} onChange={(active) => set({ ...v, active })} />
    </div>
  );
}

function ImportMenu({ meta }) {
  const ref = useRef();
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = useRm((d) => send("post", `${R}/catalog/dishes`, d), null, "Plat enregistré");
  const pick = async (f) => {
    if (!f) return;
    setBusy(true);
    const fd = new FormData(); fd.append("file", f);
    try { const r = await api.post(`${R}/ai/import-menu`, fd); setRows(r.data.dishes.map((d) => ({ ...d, keep: true }))); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); ref.current.value = ""; }
  };
  const vat = 1.1;
  return (
    <>
      <input ref={ref} type="file" accept="application/pdf,image/*" hidden onChange={(e) => pick(e.target.files[0])} />
      <button className={btnGhost} disabled={busy} onClick={() => ref.current.click()}><Upload className="h-4 w-4" />{busy ? "Lecture…" : "Importer une carte (IA)"}</button>
      {rows && (
        <Modal title={`${rows.length} plats proposés par l'IA`} onClose={() => setRows(null)} wide>
          <p className="mb-3 text-sm text-muted-foreground">Vérifiez chaque plat, en particulier les allergènes, avant de l'enregistrer. Les prix lus sur la carte sont TTC : le prix HT proposé suppose une TVA de 10 %.</p>
          <div className="space-y-3">
            {rows.map((d, i) => (
              <div key={i} className="rounded-xl border border-border p-3">
                <div className="grid gap-2 sm:grid-cols-[1fr_160px_120px_auto]">
                  <I18nIn value={d.name} onChange={(name) => setRows(rows.map((x, j) => (j === i ? { ...x, name } : x)))} />
                  <Sel value={d.category} onChange={(category) => setRows(rows.map((x, j) => (j === i ? { ...x, category } : x)))} options={Object.entries(CAT_LABEL)} />
                  <div className="text-sm text-muted-foreground">{d.price_ttc_read ? `${d.price_ttc_read} TTC` : ""}</div>
                  <button className={btn} onClick={() => { save.mutate({ ...d, price: d.price_ttc_read ? Math.round((d.price_ttc_read / vat) * 100) / 100 : 0 }); setRows(rows.filter((_, j) => j !== i)); }}>Enregistrer</button>
                </div>
                <div className="mt-2"><Chips options={allergenOpts(meta)} value={d.allergens} onChange={(allergens) => setRows(rows.map((x, j) => (j === i ? { ...x, allergens } : x)))} /></div>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </>
  );
}

function Dishes({ meta }) {
  const al = (r) => (r.allergens || []).map((a) => meta.allergens.find((x) => x.key === a)?.fr).join(", ");
  return <Crud kind="dishes" meta={meta} title="Plats de la carte et de vos menus de groupe, avec allergènes et fiche technique." toolbar={<ImportMenu meta={meta} />}
    empty={{ name: { fr: "", en: "" }, category: "plat", tax_category: "food", description: { fr: "", en: "" }, allergens: [], diets: [], price: 0, active: true }}
    columns={[["Plat", (r) => <><div className="font-medium">{tr(r.name)}</div><div className="text-xs text-muted-foreground">{tr(r.name, "en")}</div></>], ["Catégorie", (r) => CAT_LABEL[r.category]],
      ["Allergènes", al], ["Prix HT", (r) => (r.price ? money(r.price) : "—")], ["Coût portion", (r) => (r.unit_cost != null ? <>{money(r.unit_cost)} {r.margin_percent != null && <Pill tone={r.margin_percent > 30 ? "bad" : "ok"}>{r.margin_percent} %</Pill>}</> : "—")]]}
    Editor={DishEditor} />;
}

function MenuEditor({ v, set }) {
  const { data: dishes = [] } = useRq(["dishes"], `${R}/catalog/dishes`);
  const setCourse = (i, patch) => set({ ...v, courses: v.courses.map((c, j) => (j === i ? { ...c, ...patch } : c)) });
  return (
    <div className="grid gap-3">
      <L label="Nom (FR / EN)"><I18nIn value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <div className="grid gap-3 sm:grid-cols-3">
        <L label="Prix par personne HT"><NumIn value={v.price} onChange={(p) => set({ ...v, price: num(p) })} /></L>
        <L label="Minimum de couverts"><NumIn value={v.min_covers} onChange={(p) => set({ ...v, min_covers: num(p) })} /></L>
        <div className="flex items-end gap-4"><Check label="Menu enfant" checked={v.kids} onChange={(kids) => set({ ...v, kids })} /><Check label="Actif" checked={v.active} onChange={(active) => set({ ...v, active })} /></div>
      </div>
      <L label="Description (FR / EN)"><I18nIn area value={v.description} onChange={(description) => set({ ...v, description })} /></L>
      <div className="text-sm font-semibold">Services</div>
      {v.courses.map((c, i) => (
        <div key={i} className="rounded-xl border border-border p-3">
          <div className="grid gap-2 sm:grid-cols-[1fr_160px_auto]">
            <I18nIn value={c.name} onChange={(name) => setCourse(i, { name })} />
            <L label="Choix par convive"><NumIn value={c.choice_count} onChange={(n) => setCourse(i, { choice_count: Math.max(1, num(n)) })} /></L>
            <button className="text-sm text-red-600" onClick={() => set({ ...v, courses: v.courses.filter((_, j) => j !== i) })}>Retirer</button>
          </div>
          <div className="mt-2"><Chips options={dishes.map((d) => [d.id, `${tr(d.name)}${d.allergens?.length ? " ⚠" : ""}`])} value={c.dish_ids} onChange={(dish_ids) => setCourse(i, { dish_ids })} /></div>
          <div className="mt-1 text-xs text-muted-foreground">{c.dish_ids.length > 1 ? `${c.dish_ids.length} plats au choix` : "Plat unique"}</div>
        </div>
      ))}
      <button className={btnGhost} onClick={() => set({ ...v, courses: [...v.courses, { name: { fr: "", en: "" }, dish_ids: [], choice_count: 1 }] })}><Plus className="h-4 w-4" />Ajouter un service</button>
    </div>
  );
}

function MenuSuggest({ meta }) {
  const [f, setF] = useState(null);
  const [out, setOut] = useState(null);
  const m = useRm(() => send("post", `${R}/ai/menu-suggest`, { ...f, budget_per_person: num(f.budget_per_person), covers: num(f.covers), allergies: f.allergies ? f.allergies.split(",") : [] }), setOut);
  const save = useRm(() => send("post", `${R}/catalog/menus`, { name: { fr: "Menu proposé", en: "Suggested menu" }, courses: out.courses.map((c) => ({ ...c, name: { fr: c.name, en: "" } })), price: num(out.price_per_person), active: true }), () => { setF(null); setOut(null); }, "Menu créé");
  const { data: dishes = [] } = useRq(["dishes"], `${R}/catalog/dishes`);
  const nm = Object.fromEntries(dishes.map((d) => [d.id, tr(d.name)]));
  return (
    <>
      <button className={btnGhost} onClick={() => setF({ budget_per_person: 45, covers: 30, diets: [], allergies: "", season: "", event_type: "" })}><Sparkles className="h-4 w-4" />Proposer un menu (IA)</button>
      {f && (
        <Modal title="Proposition de menu" onClose={() => { setF(null); setOut(null); }}>
          <div className="grid gap-3 sm:grid-cols-3">
            <L label="Budget / pers."><NumIn value={f.budget_per_person} onChange={(v) => setF({ ...f, budget_per_person: v })} /></L>
            <L label="Couverts"><NumIn value={f.covers} onChange={(v) => setF({ ...f, covers: v })} /></L>
            <L label="Saison"><Txt value={f.season} onChange={(v) => setF({ ...f, season: v })} /></L>
          </div>
          <L label="Allergies (séparées par des virgules)" className="mt-3"><Txt value={f.allergies} onChange={(v) => setF({ ...f, allergies: v })} /></L>
          <L label="Régimes" className="mt-3"><Chips options={meta.diets.map((d) => [d.key, d.label])} value={f.diets} onChange={(diets) => setF({ ...f, diets })} /></L>
          <button className={`${btn} mt-4`} disabled={m.isPending} onClick={() => m.mutate()}>{m.isPending ? "Réflexion…" : "Proposer"}</button>
          {out && (
            <div className="mt-4 rounded-xl border border-border p-3 text-sm">
              {out.courses?.map((c, i) => <div key={i}><b>{c.name}</b> : {c.dish_ids.map((d) => nm[d]).join(" / ")}</div>)}
              <div className="mt-2">Prix suggéré : {money(out.price_per_person)}</div>
              {out.warnings?.length > 0 && <div className="mt-2 text-red-600">{out.warnings.join(" ; ")}</div>}
              <p className="mt-2 text-muted-foreground">{out.rationale}</p>
              <button className={`${btn} mt-3`} onClick={() => save.mutate()}>Créer ce menu</button>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}

function Menus({ meta }) {
  const al = (r) => (r.derived_allergens || []).map((a) => meta.allergens.find((x) => x.key === a)?.fr).join(", ");
  return <Crud kind="menus" meta={meta} title="Menus de groupe : services, plats au choix, prix par personne. Allergènes et régimes déduits des plats." toolbar={<MenuSuggest meta={meta} />}
    empty={{ name: { fr: "", en: "" }, description: { fr: "", en: "" }, courses: [{ name: { fr: "Entrée", en: "Starter" }, dish_ids: [], choice_count: 1 }, { name: { fr: "Plat", en: "Main" }, dish_ids: [], choice_count: 1 }, { name: { fr: "Dessert", en: "Dessert" }, dish_ids: [], choice_count: 1 }], price: 0, tax_category: "food", min_covers: 0, kids: false, active: true }}
    columns={[["Menu", (r) => <span className="font-medium">{tr(r.name)}</span>], ["Services", (r) => r.courses.map((c) => tr(c.name)).join(" · ")], ["Prix / pers. HT", (r) => money(r.price)], ["Allergènes", al], ["Régimes", (r) => (r.derived_diets || []).join(", ")]]}
    Editor={MenuEditor} />;
}

const PKG_TEMPLATES = {
  study_day: { name: { fr: "Journée d'étude", en: "Study day" }, visible_content: { fr: "Salle en configuration réunion, café d'accueil, pause du matin, déjeuner, pause de l'après-midi, vidéoprojecteur, eau.", en: "Meeting room, welcome coffee, morning break, lunch, afternoon break, projector, water." }, layout: "theatre", slot: "journee", includes_space: true, tax_split: [{ category: "food", pct: 70 }, { category: "room_hire", pct: 30 }] },
  half_study_day: { name: { fr: "Demi-journée d'étude", en: "Half study day" }, visible_content: { fr: "Salle en configuration réunion, café d'accueil, une pause, déjeuner.", en: "Meeting room, welcome coffee, one break, lunch." }, layout: "theatre", slot: "midi", includes_space: true, tax_split: [{ category: "food", pct: 70 }, { category: "room_hire", pct: 30 }] },
  private_party: { name: { fr: "Anniversaire / soirée privée", en: "Birthday / private party" }, visible_content: { fr: "Espace privatisé, menu, forfait boissons, gâteau.", en: "Private space, menu, drinks package, cake." }, layout: "seated", slot: "soir", includes_space: true, tax_split: [{ category: "food", pct: 80 }, { category: "alcohol", pct: 20 }] },
  cocktail: { name: { fr: "Cocktail dînatoire", en: "Cocktail reception" }, visible_content: { fr: "Espace debout, 12 pièces par personne, forfait boissons.", en: "Standing space, 12 bites per person, drinks package." }, layout: "standing", slot: "soir", includes_space: true, tax_split: [{ category: "food", pct: 75 }, { category: "alcohol", pct: 25 }] },
};

function PackageEditor({ v, set }) {
  const total = (v.tax_split || []).reduce((s, t) => s + num(t.pct), 0);
  return (
    <div className="grid gap-3">
      {!v.id && <div className="flex flex-wrap gap-2">{Object.entries(PKG_TEMPLATES).map(([k, t]) => <button key={k} className={btnGhost} onClick={() => set({ ...v, ...structuredClone(t), kind: k })}>Modèle : {t.name.fr}</button>)}</div>}
      <L label="Nom (FR / EN)"><I18nIn value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <L label="Contenu visible du client (FR / EN)"><I18nIn area value={v.visible_content} onChange={(visible_content) => set({ ...v, visible_content })} /></L>
      <div className="grid gap-3 sm:grid-cols-4">
        <L label="Tarification"><Sel value={v.pricing} onChange={(pricing) => set({ ...v, pricing })} options={[["per_person", "Par personne"], ["flat", "Forfait"]]} /></L>
        <L label="Prix HT"><NumIn value={v.price} onChange={(p) => set({ ...v, price: num(p) })} /></L>
        <L label="Configuration"><Sel value={v.layout} onChange={(layout) => set({ ...v, layout })} options={[["seated", "Assis"], ["banquet", "Banquet"], ["standing", "Cocktail"], ["theatre", "Théâtre"], ["u_shape", "En U"]]} /></L>
        <L label="Créneau"><Sel value={v.slot} onChange={(slot) => set({ ...v, slot })} options={[["midi", "Midi"], ["soir", "Soir"], ["journee", "Journée"], ["brunch", "Brunch"]]} /></L>
      </div>
      <Check label="La location de l'espace est incluse dans la formule" checked={v.includes_space} onChange={(includes_space) => set({ ...v, includes_space })} />
      <div className="text-sm font-semibold">Répartition fiscale du prix <span className={total === 100 ? "text-muted-foreground" : "text-red-600"}>({total} %)</span></div>
      {(v.tax_split || []).map((t, i) => (
        <div key={i} className="grid grid-cols-[1fr_120px_auto] gap-2">
          <Sel value={t.category} onChange={(category) => set({ ...v, tax_split: v.tax_split.map((x, j) => (j === i ? { ...x, category } : x)) })} options={Object.entries(TAX_LABEL)} />
          <NumIn value={t.pct} onChange={(p) => set({ ...v, tax_split: v.tax_split.map((x, j) => (j === i ? { ...x, pct: num(p) } : x)) })} />
          <button className="text-sm text-red-600" onClick={() => set({ ...v, tax_split: v.tax_split.filter((_, j) => j !== i) })}>Retirer</button>
        </div>
      ))}
      <button className={btnGhost} onClick={() => set({ ...v, tax_split: [...(v.tax_split || []), { category: "room_hire", pct: 0 }] })}>Ajouter une part</button>
      <Check label="Active" checked={v.active} onChange={(active) => set({ ...v, active })} />
    </div>
  );
}

function Packages() {
  return <Crud kind="packages" title="Formules prêtes à vendre (journée d'étude, anniversaire, cocktail…) : une ligne au devis, détail visible du client."
    empty={{ kind: "custom", name: { fr: "", en: "" }, visible_content: { fr: "", en: "" }, components: [], pricing: "per_person", price: 0, tax_split: [{ category: "food", pct: 100 }], includes_space: false, layout: "seated", slot: "soir", active: true }}
    columns={[["Formule", (r) => <span className="font-medium">{tr(r.name)}</span>], ["Prix HT", (r) => `${money(r.price)} ${r.pricing === "per_person" ? "/ pers." : ""}`], ["Fiscalité", (r) => r.tax_split.map((t) => `${TAX_LABEL[t.category]} ${t.pct} %`).join(" · ")]]}
    Editor={PackageEditor} />;
}

function ExtraEditor({ v, set }) {
  return (
    <div className="grid gap-3">
      <L label="Nom (FR / EN)"><I18nIn value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <div className="grid gap-3 sm:grid-cols-4">
        <L label="Type"><Sel value={v.kind} onChange={(kind) => set({ ...v, kind })} options={[["beverage", "Forfait boissons"], ["option", "Option"]]} /></L>
        <L label="Unité"><Sel value={v.unit} onChange={(unit) => set({ ...v, unit })} options={Object.entries(UNIT_LABEL)} /></L>
        <L label="Prix HT"><NumIn value={v.price} onChange={(p) => set({ ...v, price: num(p) })} /></L>
        <L label="Catégorie fiscale"><Sel value={v.tax_category} onChange={(tax_category) => set({ ...v, tax_category })} options={Object.entries(TAX_LABEL)} /></L>
      </div>
      <L label="Description (FR / EN)"><I18nIn area value={v.description} onChange={(description) => set({ ...v, description })} /></L>
    </div>
  );
}

function Extras() {
  return <Crud kind="extras" title="Apéritif, vins, open bar à l'heure, softs, café ; options (pièces cocktail, gâteau, fromage, vestiaire…)."
    empty={{ kind: "beverage", name: { fr: "", en: "" }, description: { fr: "", en: "" }, unit: "person", price: 0, tax_category: "alcohol", active: true }}
    columns={[["Nom", (r) => <span className="font-medium">{tr(r.name)}</span>], ["Type", (r) => (r.kind === "beverage" ? "Boissons" : "Option")], ["Prix HT", (r) => `${money(r.price)} ${UNIT_LABEL[r.unit]}`], ["Fiscalité", (r) => TAX_LABEL[r.tax_category]]]}
    Editor={ExtraEditor} />;
}

function FeeEditor({ v, set, meta }) {
  const { data: ests = [] } = useRq(["establishments"], `${R}/catalog/establishments`);
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <L label="Établissement"><Sel value={v.establishment_id} onChange={(establishment_id) => set({ ...v, establishment_id })} options={ests.map((e) => [e.id, e.name])} /></L>
      <L label="Type"><Sel value={v.kind} onChange={(kind) => set({ ...v, kind })} options={Object.entries(meta.fee_kinds)} /></L>
      <L label="Libellé sur le devis"><Txt value={v.label} onChange={(label) => set({ ...v, label })} /></L>
      <L label="Unité"><Sel value={v.unit} onChange={(unit) => set({ ...v, unit })} options={Object.entries(UNIT_LABEL)} /></L>
      <L label="Montant HT"><NumIn value={v.amount} onChange={(p) => set({ ...v, amount: num(p) })} /></L>
      <L label="Catégorie fiscale"><Sel value={v.tax_category} onChange={(tax_category) => set({ ...v, tax_category })} options={Object.entries(TAX_LABEL)} /></L>
      <div className="sm:col-span-3"><Check label="Ajouté automatiquement au devis quand l'événement le déclenche (bouteilles apportées, gâteau, heures tardives, vestiaire)" checked={v.auto} onChange={(auto) => set({ ...v, auto })} /></div>
    </div>
  );
}

function Fees({ meta }) {
  return (
    <div className={card}>
      <Crud kind="fees" meta={meta} title="Droit de bouchon, droit de gâteau, heure tardive, vestiaire, ménage : un montant à 0 désactive le frais."
        empty={{ establishment_id: "", kind: "corkage", label: "Droit de bouchon", unit: "bottle", amount: 0, tax_category: "fee", auto: true }}
        columns={[["Frais", (r) => r.label || meta.fee_kinds[r.kind]], ["Montant HT", (r) => (r.amount ? `${money(r.amount)} ${UNIT_LABEL[r.unit]}` : <span className="text-muted-foreground">désactivé</span>)], ["Automatique", (r) => (r.auto ? "Oui" : "Non")]]}
        Editor={FeeEditor} />
    </div>
  );
}
