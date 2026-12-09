// Actions de la carte, chacune enregistrée dans l'historique avec son retour arrière.
//
// Les vues appellent ces fonctions au lieu de l'API : l'action est faite, puis l'étape
// d'annulation est enregistrée seulement si le serveur l'a acceptée.
import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { type Annotation, type AnnotationInput, api, type CheckConfig, type SketchInput, type ChecklistItem, type PasteItem, type Dependency, type NodeChanges, type PlanNode, STATUS_LABEL, type TrashedNode } from "./api";
import { historyFor, type Step, UndoConflict } from "./history";
import { t } from "./i18n";
import { type Spot, spotOf } from "./treeGrid";

type Pos = { id: string; x: number | null; y: number | null };
type Kind = PlanNode["kind"];

const q = (title: string) => t("« {title} »", { title });

function sameValue(key: string, a: unknown, b: unknown): boolean {
  if (key === "due_at" || key === "start_at") {
    const ta = a ? new Date(String(a)).getTime() : null, tb = b ? new Date(String(b)).getTime() : null;
    return ta === tb;
  }
  return (a ?? null) === (b ?? null);
}

function patchLabel(node: PlanNode, changes: NodeChanges): string {
  const keys = Object.keys(changes);
  if (keys.length === 1 && changes.title !== undefined) return t("renommer {a} en {b}", { a: q(node.title), b: q(changes.title) });
  if (keys.length === 1 && changes.status !== undefined) {
    return t("passer {title} à « {status} »", { title: q(node.title), status: STATUS_LABEL[changes.status] });
  }
  if (keys.length === 1 && changes.is_key_point !== undefined) return t("point clé de {title}", { title: q(node.title) });
  if (keys.length === 1 && "moscow" in changes) return t("priorité de {title}", { title: q(node.title) });
  if (keys.length === 1 && "color" in changes) return t("couleur de {title}", { title: q(node.title) });
  if (keys.length === 1 && changes.weight !== undefined) return t("poids de {title}", { title: q(node.title) });
  if (keys.length === 1 && "due_at" in changes) return t("échéance de {title}", { title: q(node.title) });
  if (keys.length === 1 && ("start_at" in changes || "duration_min" in changes)) return t("planning de {title}", { title: q(node.title) });
  if (keys.length === 1 && ("rollback_plan" in changes || "rollback_min" in changes)) {
    return t("retour arrière de {title}", { title: q(node.title) });
  }
  if (keys.length === 1 && changes.is_no_return !== undefined) return t("point de non-retour de {title}", { title: q(node.title) });
  return t("modifier {title}", { title: q(node.title) });
}

export function mapActions(projectId: string, qc: ReturnType<typeof useQueryClient>) {
  const history = historyFor(projectId);
  const pid = projectId;
  const reload = () => {
    qc.invalidateQueries({ queryKey: ["nodes", pid] });
    qc.invalidateQueries({ queryKey: ["deps", pid] });
    qc.invalidateQueries({ queryKey: ["trash", pid] });
    qc.invalidateQueries({ queryKey: ["schedule", pid] });
    qc.invalidateQueries({ queryKey: ["annotations", pid] });
  };
  /** Carte relue sur le serveur, pour travailler sur l'état réel et pas sur l'affichage. */
  const fresh = () => qc.fetchQuery({ queryKey: ["nodes", pid], queryFn: () => api.nodes(pid), staleTime: 0 });
  const changed = (title: string) => new UndoConflict(t("{title} a été modifiée depuis, par vous ou par quelqu'un d'autre. Rien n'a été changé.", { title: q(title) }));
  async function current(id: string, title: string): Promise<PlanNode> {
    const n = (await fresh()).find((k) => k.id === id);
    if (!n) throw new UndoConflict(t("{title} n'est plus sur la carte.", { title: q(title) }));
    return n;
  }
  /** Enregistre l'étape ; chaque sens recharge la carte une fois fini. */
  const record = (step: Step, notice?: string) => history.record({
    label: step.label,
    undo: async () => { try { await step.undo(); } finally { reload(); } },
    redo: async () => { try { await step.redo(); } finally { reload(); } },
  }, notice);
  const positions = (all: PlanNode[], ids?: Set<string>): Pos[] =>
    all.filter((n) => !ids || ids.has(n.id)).map((n) => ({ id: n.id, x: n.x, y: n.y }));
  async function putPositions(list: Pos[]) {
    const there = new Set((await fresh()).map((n) => n.id));
    const keep = list.filter((p) => there.has(p.id));
    if (keep.length) await api.saveLayout(pid, keep);
  }
  function subtree(id: string, all: PlanNode[]): Set<string> {
    const out = new Set([id]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const n of all) if (n.parent_id && out.has(n.parent_id) && !out.has(n.id)) { out.add(n.id); grew = true; }
    }
    return out;
  }

  /** Supprime une tâche (et ses sous-tâches) ; la corbeille garde de quoi la remettre. */
  async function trashNode(id: string): Promise<string> {
    return (await api.deleteNode(pid, id)).trash_id;
  }

  return {
    history,

    async create(body: { parent_id: string | null; kind: Kind; title: string }): Promise<PlanNode> {
      const n = await api.addNode(pid, body);
      let trashId = "";
      record({
        label: t("ajouter {title}", { title: q(n.title) }),
        undo: async () => {
          const all = await fresh();
          const cur = all.find((k) => k.id === n.id);
          if (!cur) throw new UndoConflict(t("{title} n'est plus sur la carte.", { title: q(n.title) }));
          // Quelqu'un y a rattaché des tâches entre-temps : on ne les emporte pas.
          if (all.some((k) => k.parent_id === n.id)) throw changed(cur.title);
          trashId = await trashNode(n.id);
        },
        redo: async () => { await api.restoreNode(pid, trashId); },
      });
      reload();
      return n;
    },

    async remove(node: PlanNode, all: PlanNode[]) {
      let trashId = await trashNode(node.id);
      const sub = subtree(node.id, all).size - 1;
      const label = sub ? t("supprimer {title} et {n} sous-tâche(s)", { title: q(node.title), n: sub })
        : t("supprimer {title}", { title: q(node.title) });
      record({
        label,
        undo: async () => { await api.restoreNode(pid, trashId); },
        redo: async () => { await current(node.id, node.title); trashId = await trashNode(node.id); },
      }, t("{title} supprimée.", { title: q(node.title) }));
      reload();
    },

    /** Remet une tâche depuis la corbeille de la carte. */
    async restore(entry: TrashedNode): Promise<string[]> {
      const r = await api.restoreNode(pid, entry.id);
      let trashId = entry.id;
      record({
        label: t("restaurer {title}", { title: q(entry.title) }),
        undo: async () => { await current(entry.root_id, entry.title); trashId = await trashNode(entry.root_id); },
        redo: async () => { await api.restoreNode(pid, trashId); },
      });
      reload();
      return r.notes;
    },

    async patch(node: PlanNode, changes: NodeChanges): Promise<PlanNode> {
      const before: Record<string, unknown> = {};
      for (const k of Object.keys(changes)) before[k] = (node as unknown as Record<string, unknown>)[k] ?? null;
      const out = await api.patchNode(pid, node.id, { ...changes, version: node.version });
      const swap = async (from: Record<string, unknown>, to: Record<string, unknown>) => {
        const cur = await current(node.id, node.title);
        for (const [k, v] of Object.entries(from)) {
          if (!sameValue(k, (cur as unknown as Record<string, unknown>)[k], v)) throw changed(cur.title);
        }
        await api.patchNode(pid, node.id, { ...(to as NodeChanges), version: cur.version });
      };
      record({
        label: patchLabel(node, changes),
        undo: () => swap(changes, before),
        redo: () => swap(before, changes),
      });
      reload();
      return out;
    },

    /** Rattache une tâche à un autre parent (null : à la racine). */
    async move(node: PlanNode, parent: string | null, all: PlanNode[]) {
      const from = node.parent_id;
      const was = positions(all, subtree(node.id, all));
      await api.moveNode(pid, node.id, parent, node.version);
      const go = async (expected: string | null, target: string | null) => {
        const cur = await current(node.id, node.title);
        if (cur.parent_id !== expected) throw changed(cur.title);
        await api.moveNode(pid, node.id, target, cur.version);
      };
      const target = parent ? all.find((n) => n.id === parent) : undefined;
      record({
        label: target ? t("rattacher {a} à {b}", { a: q(node.title), b: q(target.title) }) : t("détacher {title}", { title: q(node.title) }),
        undo: async () => { await go(parent, from); await putPositions(was); },
        redo: () => go(from, parent),
      });
      reload();
    },

    /**
     * Range une tâche (avec ses sous-tâches) à un rang précis, chez son parent ou chez un autre :
     * monter, descendre, indenter, désindenter ou glisser-déposer dans la vue Arbre. Une étape
     * d'annulation, qui la remet à son ancien parent et à son ancien rang.
     */
    async reorder(node: PlanNode, to: Spot, all: PlanNode[], label: string) {
      const from = spotOf(all, node.id);
      if (!from) return;
      const was = positions(all, subtree(node.id, all));
      await api.moveNode(pid, node.id, to.parent, node.version, to.index);
      const go = async (target: Spot) => {
        const cur = await current(node.id, node.title);
        await api.moveNode(pid, node.id, target.parent, cur.version, target.index);
      };
      record({
        label,
        undo: async () => { await go(from); if (from.parent !== to.parent) await putPositions(was); },
        redo: () => go(to),
      });
      reload();
    },

    /**
     * Tuiles déplacées à la main (purement visuel). Une grappe entière part en une seule requête
     * et forme une seule étape d'annulation ; label la décrit quand on la connaît mieux.
     */
    async place(moved: Pos[], all: PlanNode[], label?: string) {
      const ids = new Set(moved.map((m) => m.id));
      const was = positions(all, ids);
      await api.saveLayout(pid, moved);
      // Carte en mémoire mise à jour sans la relire : pas de saut d'affichage, et le prochain
      // déplacement part des bonnes positions pour son annulation.
      const at = new Map(moved.map((m) => [m.id, m]));
      qc.setQueryData<PlanNode[]>(["nodes", pid], (old) =>
        old?.map((n) => { const m = at.get(n.id); return m ? { ...n, x: m.x, y: m.y } : n; }));
      const one = moved.length === 1 ? all.find((n) => n.id === moved[0].id) : undefined;
      record({
        label: label ?? (one ? t("déplacer {title}", { title: q(one.title) }) : t("déplacer {n} tuiles", { n: moved.length })),
        undo: () => putPositions(was),
        redo: () => putPositions(moved),
      });
    },

    async resetLayout(all: PlanNode[]) {
      const was = positions(all);
      await api.resetLayout(pid);
      record({
        label: t("réorganiser la carte"),
        undo: () => putPositions(was),
        redo: () => api.resetLayout(pid),
      });
      reload();
    },

    async addDependency(d: Dependency, all: PlanNode[]) {
      await api.addDependency(pid, d);
      const a = all.find((n) => n.id === d.depends_on_id)?.title ?? "?", b = all.find((n) => n.id === d.node_id)?.title ?? "?";
      record({
        label: t("relier {a} avant {b}", { a: q(a), b: q(b) }),
        undo: () => api.removeDependency(pid, d),
        redo: async () => { await api.addDependency(pid, d); },
      });
      reload();
    },

    async removeDependency(d: Dependency, all: PlanNode[]) {
      await api.removeDependency(pid, d);
      const a = all.find((n) => n.id === d.depends_on_id)?.title ?? "?", b = all.find((n) => n.id === d.node_id)?.title ?? "?";
      record({
        label: t("retirer le lien {a} avant {b}", { a: q(a), b: q(b) }),
        undo: async () => { await api.addDependency(pid, d); },
        redo: () => api.removeDependency(pid, d),
      });
      reload();
    },

    /** Affecte une personne, ou change son rôle de responsable (lead défini). */
    async assign(node: PlanNode, personId: string, name: string, lead?: boolean) {
      const prev = node.assignees.find((a) => a.user_id === personId);
      const prevLead = node.assignees.find((a) => a.is_lead);
      await api.addAssignee(pid, node.id, personId, lead);
      const label = prev ? (lead ? t("désigner {name} responsable de {title}", { name, title: q(node.title) })
        : t("retirer le rôle de responsable à {name}", { name }))
        : t("affecter {name} à {title}", { name, title: q(node.title) });
      record({
        label,
        undo: async () => {
          await current(node.id, node.title);
          if (!prev) await api.removeAssignee(pid, node.id, personId);
          else await api.addAssignee(pid, node.id, personId, prev.is_lead);
          if (lead && prevLead && prevLead.user_id !== personId) await api.addAssignee(pid, node.id, prevLead.user_id, true);
        },
        redo: async () => { await current(node.id, node.title); await api.addAssignee(pid, node.id, personId, lead); },
      });
      reload();
    },

    async unassign(node: PlanNode, personId: string, name: string) {
      const prev = node.assignees.find((a) => a.user_id === personId);
      await api.removeAssignee(pid, node.id, personId);
      record({
        label: t("retirer {name} de {title}", { name, title: q(node.title) }),
        undo: async () => { await api.addAssignee(pid, node.id, personId, prev?.is_lead ?? false); },
        redo: () => api.removeAssignee(pid, node.id, personId).then(() => undefined),
      });
      reload();
    },

    // --- Check-lists --------------------------------------------------------------------------

    async toggleItem(node: PlanNode, item: ChecklistItem, done: boolean) {
      await api.toggle(pid, item.id, done);
      const flip = async (expected: boolean) => {
        const cur = (await current(node.id, node.title)).checklist.find((c) => c.id === item.id);
        if (!cur) throw new UndoConflict(t("{title} n'est plus dans la check-list.", { title: q(item.label) }));
        if (cur.is_done !== expected) throw changed(item.label);
        await api.toggle(pid, item.id, !expected);
      };
      record({
        label: done ? t("cocher {title}", { title: q(item.label) }) : t("décocher {title}", { title: q(item.label) }),
        undo: () => flip(done),
        redo: () => flip(!done),
      });
      reload();
    },

    async addItem(node: PlanNode, label: string) {
      const known = new Set(node.checklist.map((c) => c.id));
      const out = await api.addItem(pid, node.id, label);
      const added = out.checklist.find((c) => !known.has(c.id));
      if (added) {
        const position = out.checklist.indexOf(added);
        record({
          label: t("ajouter {title} à la check-list", { title: q(added.label) }),
          undo: () => api.deleteItem(pid, added.id).then(() => undefined),
          redo: () => api.addItem(pid, node.id, added.label, { id: added.id, is_blocking: added.is_blocking, position }).then(() => undefined),
        });
      }
      reload();
    },

    async editItem(node: PlanNode, item: ChecklistItem, body: { label?: string; is_blocking?: boolean }) {
      const before = { label: item.label, is_blocking: item.is_blocking };
      const after = { ...before, ...body };
      await api.editItem(pid, item.id, body);
      const swap = async (expected: typeof before, target: typeof before) => {
        const cur = (await current(node.id, node.title)).checklist.find((c) => c.id === item.id);
        if (!cur) throw new UndoConflict(t("{title} n'est plus dans la check-list.", { title: q(item.label) }));
        if (cur.label !== expected.label || cur.is_blocking !== expected.is_blocking) throw changed(cur.label);
        await api.editItem(pid, item.id, target);
      };
      record({
        label: body.label !== undefined ? t("renommer {a} en {b}", { a: q(item.label), b: q(body.label) })
          : t("rendre {title} bloquant ou non", { title: q(item.label) }),
        undo: () => swap(after, before),
        redo: () => swap(before, after),
      });
      reload();
    },

    /** Rattache, change (config) ou retire (null) la vérification automatique d'un élément. */
    async setCheck(node: PlanNode, item: ChecklistItem, config: CheckConfig | null) {
      const prev: CheckConfig | null = item.check
        ? { kind: item.check.kind, target: item.check.target, port: item.check.port ?? null, expect: item.check.expect ?? null }
        : null;
      const apply = (c: CheckConfig | null) => (c ? api.setCheck(pid, item.id, c) : api.dropCheck(pid, item.id));
      await apply(config);
      const back = async (target: CheckConfig | null) => {
        const cur = (await current(node.id, node.title)).checklist.find((c) => c.id === item.id);
        if (!cur) throw new UndoConflict(t("{title} n'est plus dans la check-list.", { title: q(item.label) }));
        await apply(target);
      };
      record({
        label: config ? t("vérification de {title}", { title: q(item.label) }) : t("retrait de la vérification de {title}", { title: q(item.label) }),
        undo: () => back(prev),
        redo: () => back(config),
      });
      reload();
    },

    async deleteItem(node: PlanNode, item: ChecklistItem) {
      const position = node.checklist.findIndex((c) => c.id === item.id);
      await api.deleteItem(pid, item.id);
      record({
        label: t("supprimer {title} de la check-list", { title: q(item.label) }),
        undo: () => api.addItem(pid, node.id, item.label, {
          id: item.id, is_blocking: item.is_blocking, is_done: item.is_done, position, cells: item.cells,
        }).then(() => undefined),
        redo: () => api.deleteItem(pid, item.id).then(() => undefined),
      });
      reload();
    },

    async reorderItems(node: PlanNode, ids: string[]) {
      const was = node.checklist.map((c) => c.id);
      await api.reorderItems(pid, node.id, ids);
      const go = async (expected: string[], target: string[]) => {
        const cur = (await current(node.id, node.title)).checklist.map((c) => c.id);
        if (cur.join() !== expected.join()) throw changed(node.title);
        await api.reorderItems(pid, node.id, target);
      };
      record({
        label: t("changer l'ordre de la check-list de {title}", { title: q(node.title) }),
        undo: () => go(ids, was),
        redo: () => go(was, ids),
      });
      reload();
    },

    /** Liste collée (tableau ou texte), ajoutée d'un coup : une seule étape Ctrl+Z. */
    async pasteItems(node: PlanNode, items: PasteItem[], columns?: string[] | null) {
      const known = new Set(node.checklist.map((c) => c.id));
      const columnsBefore = node.checklist_columns ?? null;
      const out = await api.pasteItems(pid, node.id, items, columns);
      const added = out.checklist.map((c, position) => ({ c, position })).filter(({ c }) => !known.has(c.id));
      if (added.length) {
        record({
          label: t("coller {n} élément(s) dans la check-list de {title}", { n: added.length, title: q(node.title) }),
          undo: async () => {
            for (const { c } of added) await api.deleteItem(pid, c.id);
            if (columns) await api.setChecklistColumns(pid, node.id, columnsBefore);
          },
          redo: async () => {
            for (const { c, position } of added) {
              await api.addItem(pid, node.id, c.label, { id: c.id, is_blocking: c.is_blocking, is_done: c.is_done, position, cells: c.cells });
            }
            if (columns) await api.setChecklistColumns(pid, node.id, out.checklist_columns ?? null);
          },
        });
      }
      reload();
      return added.length;
    },

    /** Colonnes du tableau de la check-list (null = simple liste). */
    async setChecklistColumns(node: PlanNode, columns: string[] | null) {
      const before = node.checklist_columns ?? null;
      await api.setChecklistColumns(pid, node.id, columns);
      record({
        label: columns ? t("afficher la check-list de {title} en tableau", { title: q(node.title) })
          : t("afficher la check-list de {title} en liste", { title: q(node.title) }),
        undo: () => api.setChecklistColumns(pid, node.id, before).then(() => undefined),
        redo: () => api.setChecklistColumns(pid, node.id, columns).then(() => undefined),
      });
      reload();
    },

    async applyTemplate(node: PlanNode, key: string, name: string) {
      const known = new Set(node.checklist.map((c) => c.id));
      const out = await api.applyTemplate(pid, node.id, key);
      const added = out.checklist.map((c, position) => ({ c, position })).filter(({ c }) => !known.has(c.id));
      if (added.length) {
        record({
          label: t("appliquer le modèle {name} à {title}", { name: q(name), title: q(node.title) }),
          undo: async () => { for (const { c } of added) await api.deleteItem(pid, c.id); },
          redo: async () => {
            for (const { c, position } of added) await api.addItem(pid, node.id, c.label, { id: c.id, is_blocking: c.is_blocking, position });
          },
        });
      }
      reload();
    },

    /**
     * Dessin reconnu appliqué d'un coup : tâches, check-lists, dépendances et annotations.
     * Une seule étape Ctrl+Z, qui retire tout ce que le dessin a créé.
     */
    async applySketch(input: SketchInput, label: string) {
      const out = await api.applySketch(pid, input);
      const created = new Set(Object.values(out.nodes));
      const parentOf = new Map(input.nodes.map((n) => [out.nodes[n.ref], n.parent ? out.nodes[n.parent] ?? n.parent : null]));
      // Racines de ce qui a été créé : les supprimer emporte leurs sous-tâches et leurs dépendances.
      const roots = [...created].filter((id) => !created.has(parentOf.get(id) ?? ""));
      const outside = out.dependencies.filter((d) => !created.has(d.node_id) && !created.has(d.depends_on_id));
      const notes = input.annotations.map((a, i) => ({ ...a, id: out.annotations[i] }));
      let trash: string[] = [];
      record({
        label,
        undo: async () => {
          const all = await fresh();
          const there = new Set(all.map((n) => n.id));
          trash = [];
          for (const id of roots) if (there.has(id)) trash.push(await trashNode(id));
          for (const d of outside) await api.removeDependency(pid, d).catch(() => undefined);
          for (const a of notes) await api.deleteAnnotation(pid, a.id).catch(() => undefined);
        },
        redo: async () => {
          for (const tid of trash) await api.restoreNode(pid, tid);
          for (const d of outside) await api.addDependency(pid, d).catch(() => undefined);
          for (const a of notes) await api.addAnnotation(pid, a);
        },
      });
      reload();
      return out;
    },

    async addAnnotation(input: AnnotationInput, label: string) {
      const a = await api.addAnnotation(pid, input);
      const again: AnnotationInput = { ...input, id: a.id };
      record({
        label,
        undo: () => api.deleteAnnotation(pid, a.id),
        redo: () => api.addAnnotation(pid, again).then(() => undefined),
      });
      reload();
      return a;
    },

    async removeAnnotation(a: Annotation) {
      const back: AnnotationInput = {
        id: a.id, kind: a.kind, x: a.x, y: a.y, w: a.w, h: a.h, color: a.color,
        strokes: a.data.strokes, text: a.data.text, shape: a.data.shape,
      };
      await api.deleteAnnotation(pid, a.id);
      const label = a.kind === "note" ? t("supprimer la bulle {title}", { title: q(a.data.text ?? "") }) : t("supprimer un dessin");
      record({
        label,
        undo: () => api.addAnnotation(pid, back).then(() => undefined),
        redo: () => api.deleteAnnotation(pid, a.id),
      }, a.kind === "note" ? t("Bulle supprimée.") : t("Dessin supprimé."));
      reload();
    },

    async patchAnnotation(a: Annotation, changes: { x?: number; y?: number; text?: string }) {
      const before: { x?: number; y?: number; text?: string } = {};
      if (changes.x !== undefined) before.x = a.x;
      if (changes.y !== undefined) before.y = a.y;
      if (changes.text !== undefined) before.text = a.data.text;
      await api.patchAnnotation(pid, a.id, { version: a.version, ...changes });
      const go = async (target: typeof changes) => {
        const cur = (await api.annotations(pid)).find((x) => x.id === a.id);
        if (!cur) throw new UndoConflict(t("Cette annotation n'est plus sur la carte."));
        await api.patchAnnotation(pid, a.id, { version: cur.version, ...target });
      };
      record({
        label: changes.text !== undefined ? t("modifier une bulle") : t("déplacer une annotation"),
        undo: () => go(before),
        redo: () => go(changes),
      });
      reload();
    },
  };
}

export type MapActions = ReturnType<typeof mapActions>;

export function useMapActions(projectId: string): MapActions {
  const qc = useQueryClient();
  return useMemo(() => mapActions(projectId, qc), [projectId, qc]);
}
