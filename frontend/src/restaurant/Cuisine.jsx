import { useState } from "react";
import { Plus, Sparkles } from "lucide-react";
import { Loading } from "@/components/common";
import { Chips, L, Modal, NumIn, Pill, R, Sel, Txt, areaCls, btn, btnGhost, card, money, num, send, tr, useRm, useRq } from "./core";
import { Crud } from "./Carte";

const SUBS = [["ingredients", "Ingrédients"], ["recipes", "Fiches techniques"], ["costs", "Coûts et ratios"], ["production", "Production et commandes"]];
const UNITS = ["kg", "g", "l", "cl", "ml", "piece", "botte"];

export default function Cuisine({ meta }) {
  const [sub, setSub] = useState("ingredients");
  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-1.5">{SUBS.map(([k, l]) => <button key={k} className={sub === k ? btn : btnGhost} onClick={() => setSub(k)}>{l}</button>)}</div>
      {sub === "ingredients" && <Ingredients meta={meta} />}
      {sub === "recipes" && <Recipes meta={meta} />}
      {sub === "costs" && <Costs meta={meta} />}
      {sub === "production" && <Production />}
    </div>
  );
}

function IngredientEditor({ v, set, meta }) {
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <L label="Nom" className="sm:col-span-2"><Txt value={v.name} onChange={(name) => set({ ...v, name })} /></L>
      <L label="Unité d'achat"><Sel value={v.unit} onChange={(unit) => set({ ...v, unit })} options={UNITS} /></L>
      {meta.can_see_costs && <L label="Prix d'achat HT par unité"><NumIn value={v.purchase_price} onChange={(p) => set({ ...v, purchase_price: num(p) })} /></L>}
      <L label="Rendement (%)"><NumIn value={v.yield_pct} onChange={(p) => set({ ...v, yield_pct: Math.min(100, Math.max(1, num(p))) })} /></L>
      <L label="Fournisseur"><Txt value={v.supplier} onChange={(supplier) => set({ ...v, supplier })} /></L>
      <L label="Allergènes" className="sm:col-span-3"><Chips options={meta.allergens.map((a) => [a.key, a.fr])} value={v.allergens} onChange={(allergens) => set({ ...v, allergens })} /></L>
    </div>
  );
}

function Ingredients({ meta }) {
  return <Crud kind="ingredients" meta={meta} title="Ingrédients avec prix d'achat, rendement (perte au parage) et allergènes. Les prix se mettent à jour depuis les factures d'achat."
    empty={{ name: "", unit: "kg", purchase_price: 0, supplier: "", allergens: [], yield_pct: 100 }}
    columns={[["Ingrédient", (r) => <span className="font-medium">{r.name}</span>], ["Unité", (r) => r.unit], ["Prix d'achat", (r) => (r.purchase_price != null ? `${money(r.purchase_price)} / ${r.unit}` : "—")], ["Rendement", (r) => `${r.yield_pct} %`], ["Fournisseur", (r) => r.supplier || "—"]]}
    Editor={IngredientEditor} />;
}

function RecipeEditor({ v, set }) {
  const { data: ings = [] } = useRq(["ingredients"], `${R}/catalog/ingredients`);
  const { data: recs = [] } = useRq(["recipes"], `${R}/catalog/recipes`);
  const { data: dishes = [] } = useRq(["dishes"], `${R}/catalog/dishes`);
  const ai = useRm(() => send("post", `${R}/ai/recipe-suggest`, { name: v.name, portions: Math.max(1, Math.round(num(v.portions))) }), (o) => {
    set({ ...v, steps: o.steps || v.steps, prep_minutes: o.prep_minutes || v.prep_minutes, lines: [...v.lines, ...(o.lines || []).filter((l) => l.ingredient_id).map((l) => ({ ingredient_id: l.ingredient_id, sub_recipe_id: "", qty: num(l.qty), unit: l.unit }))],
      ai_missing: (o.lines || []).filter((l) => !l.ingredient_id).map((l) => `${l.name} (${l.qty} ${l.unit})`) });
  }, "Proposition ajoutée : vérifiez les quantités");
  const setLine = (i, patch) => set({ ...v, lines: v.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) });
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-4">
        <L label="Nom" className="sm:col-span-2"><Txt value={v.name} onChange={(name) => set({ ...v, name })} /></L>
        <L label="Portions"><NumIn value={v.portions} onChange={(p) => set({ ...v, portions: num(p) || 1 })} /></L>
        <L label="Temps (min)"><NumIn value={v.prep_minutes} onChange={(p) => set({ ...v, prep_minutes: num(p) })} /></L>
        <L label="Plat lié" className="sm:col-span-2"><Sel value={v.dish_id} onChange={(dish_id) => set({ ...v, dish_id })} empty="— (sous-recette)" options={dishes.map((d) => [d.id, tr(d.name)])} /></L>
        <div className="flex items-end sm:col-span-2"><button className={btnGhost} disabled={!v.name || ai.isPending} onClick={() => ai.mutate()}><Sparkles className="h-4 w-4" />Proposer les ingrédients (IA)</button></div>
      </div>
      {v.ai_missing?.length > 0 && <div className="rounded-lg bg-amber-50 p-2 text-xs text-amber-800">Ingrédients à créer d'abord : {v.ai_missing.join(", ")}</div>}
      <div className="text-sm font-semibold">Ingrédients et sous-recettes</div>
      {v.lines.map((l, i) => (
        <div key={i} className="grid grid-cols-[1fr_100px_100px_auto] gap-2">
          <Sel value={l.sub_recipe_id ? `r:${l.sub_recipe_id}` : l.ingredient_id ? `i:${l.ingredient_id}` : ""} onChange={(x) => setLine(i, x.startsWith("r:") ? { sub_recipe_id: x.slice(2), ingredient_id: "", unit: "portion" } : { ingredient_id: x.slice(2), sub_recipe_id: "", unit: ings.find((g) => g.id === x.slice(2))?.unit || l.unit })} empty="Choisir…"
            options={[...ings.map((g) => [`i:${g.id}`, g.name]), ...recs.filter((r) => r.id !== v.id).map((r) => [`r:${r.id}`, `Sous-recette : ${r.name}`])]} />
          <NumIn value={l.qty} onChange={(q) => setLine(i, { qty: num(q) })} />
          {l.sub_recipe_id ? <div className="self-center text-sm text-muted-foreground">portion(s)</div> : <Sel value={l.unit} onChange={(unit) => setLine(i, { unit })} options={UNITS} />}
          <button className="text-sm text-red-600" onClick={() => set({ ...v, lines: v.lines.filter((_, j) => j !== i) })}>×</button>
        </div>
      ))}
      <button className={btnGhost} onClick={() => set({ ...v, lines: [...v.lines, { ingredient_id: "", sub_recipe_id: "", qty: 0, unit: "g" }] })}><Plus className="h-4 w-4" />Ajouter une ligne</button>
      <L label="Étapes"><textarea className={areaCls} value={v.steps} onChange={(e) => set({ ...v, steps: e.target.value })} /></L>
    </div>
  );
}

function Recipes({ meta }) {
  return <Crud kind="recipes" meta={meta} title="Fiches techniques : coût matière par portion, sous-recettes (fonds, sauces, pâtes), allergènes déduits des ingrédients."
    empty={{ name: "", dish_id: "", portions: 4, lines: [], steps: "", prep_minutes: 0 }}
    columns={[["Fiche", (r) => <span className="font-medium">{r.name}</span>], ["Portions", (r) => r.portions], ["Coût / portion", (r) => (r.cost_error ? <Pill tone="bad">{r.cost_error}</Pill> : r.unit_cost != null ? money(r.unit_cost) : "—")],
      ["Allergènes", (r) => (r.derived_allergens || []).map((a) => meta.allergens.find((x) => x.key === a)?.fr).join(", ")]]}
    Editor={RecipeEditor} />;
}

function Costs({ meta }) {
  const { data, isLoading, error } = useRq(["costs"], `${R}/costs`, { enabled: meta.can_see_costs, retry: false });
  if (!meta.can_see_costs) return <div className="text-sm text-muted-foreground">Votre profil ne permet pas de voir les coûts.</div>;
  if (isLoading) return <Loading />;
  if (error) return <div className="text-sm text-red-600">Impossible de charger les coûts.</div>;
  return (
    <div className="overflow-x-auto rounded-2xl border border-border">
      <div className="p-3 text-sm text-muted-foreground">Alerte au-delà de {data.threshold} % de coût matière (réglable dans Réglages).</div>
      <table className="w-full text-sm">
        <thead className="bg-secondary text-left text-xs uppercase text-muted-foreground"><tr><th className="p-3">Type</th><th className="p-3">Nom</th><th className="p-3">Coût matière</th><th className="p-3">Prix de vente HT</th><th className="p-3">Ratio</th></tr></thead>
        <tbody>{data.rows.map((r) => <tr key={r.type + r.id} className="border-t border-border"><td className="p-3">{r.type === "menu" ? "Menu" : "Plat"}</td><td className="p-3">{r.name}</td><td className="p-3">{r.unit_cost != null ? money(r.unit_cost) : "Pas de fiche"}</td><td className="p-3">{r.price ? money(r.price) : "—"}</td><td className="p-3">{r.margin_percent != null ? <Pill tone={r.alert ? "bad" : "ok"}>{r.margin_percent} %</Pill> : "—"}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

function Production() {
  const today = new Date().toISOString().slice(0, 10);
  const [p, setP] = useState({ start: today, end: new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10) });
  const { data, isLoading } = useRq(["production", p.start, p.end], `${R}/production`, { params: p });
  const [show, setShow] = useState(null);
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end gap-3"><L label="Du"><Txt type="date" value={p.start} onChange={(start) => setP({ ...p, start })} /></L><L label="Au"><Txt type="date" value={p.end} onChange={(end) => setP({ ...p, end })} /></L></div>
      {isLoading || !data ? <Loading /> : (
        <div className="space-y-4">
          <div className={card}><div className="mb-1 text-sm font-semibold">{data.events.length} événement(s)</div><div className="text-sm text-muted-foreground">{data.events.map((e) => `${e.date} ${e.title}`).join(" · ") || "Aucun"}</div>
            <div className="mt-2 text-sm">{data.dishes.map((d) => `${d.portions} × ${d.name}`).join(" · ")}</div>
            {data.dishes_without_recipe.length > 0 && <div className="mt-2 text-xs text-amber-700">Sans fiche technique : {data.dishes_without_recipe.map((d) => `${d.name} (${d.portions})`).join(", ")}</div>}</div>
          {data.groups.map((g) => (
            <div key={g.supplier} className={card}>
              <div className="mb-2 flex items-center justify-between"><div className="font-semibold">{g.supplier}</div><div className="flex items-center gap-3 text-sm">{g.total != null && money(g.total)}<button className={btnGhost} onClick={() => setShow(g)}>Bon de commande</button></div></div>
              <table className="w-full text-sm"><tbody>{g.items.map((i) => <tr key={i.ingredient_id} className="border-t border-border"><td className="py-1.5">{i.name}</td><td className="py-1.5 text-right">{i.qty} {i.unit}</td></tr>)}</tbody></table>
            </div>
          ))}
        </div>
      )}
      {show && <Modal title={`Bon de commande — ${show.supplier}`} onClose={() => setShow(null)}><textarea className={`${areaCls} min-h-[260px] font-mono`} readOnly value={`Bonjour,\n\nPour la période du ${p.start} au ${p.end}, merci de nous livrer :\n${show.items.map((i) => `- ${i.name} : ${i.qty} ${i.unit}`).join("\n")}\n\nMerci,`} /><p className="mt-2 text-xs text-muted-foreground">Copiez ce texte dans un e-mail depuis la Messagerie.</p></Modal>}
    </div>
  );
}
