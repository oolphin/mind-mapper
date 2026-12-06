import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Background, Controls, type Edge, Handle, type Node, type NodeProps, Position, ReactFlow } from "@xyflow/react";
import { useMemo, useState } from "react";
import { api, type Person, type PlanNode, STATUS_LABEL } from "../api";
import { NodePanel } from "./NodePanel";

const W = 220, H = 56, GX = 60, GY = 18;

type CardData = { node: PlanNode; done: number; total: number; who: string };

function progress(n: PlanNode, all: PlanNode[]): { done: number; total: number } {
  const kids = all.filter((k) => k.parent_id === n.id);
  return kids.reduce(
    (acc, k) => { const p = progress(k, all); return { done: acc.done + p.done, total: acc.total + p.total }; },
    { done: n.checklist.filter((c) => c.is_done).length, total: n.checklist.length },
  );
}

/** Disposition en arbre horizontal : une feuille par ligne, le parent centré sur ses enfants. */
function layout(all: PlanNode[], people: Map<string, string>): { nodes: Node<CardData>[]; edges: Edge[] } {
  const nodes: Node<CardData>[] = [];
  const edges: Edge[] = [];
  let row = 0;
  const place = (n: PlanNode, depth: number): number => {
    const kids = all.filter((k) => k.parent_id === n.id).sort((a, b) => a.position - b.position);
    const y = kids.length
      ? (() => { const ys = kids.map((k) => place(k, depth + 1)); return (ys[0] + ys[ys.length - 1]) / 2; })()
      : row++ * (H + GY);
    for (const k of kids) edges.push({ id: `${n.id}-${k.id}`, source: n.id, target: k.id });
    nodes.push({ id: n.id, type: "card", position: { x: depth * (W + GX), y }, data: { node: n, ...progress(n, all), who: people.get(n.assignment?.user_id ?? "") ?? "" } });
    return y;
  };
  all.filter((n) => !n.parent_id).sort((a, b) => a.position - b.position).forEach((r) => place(r, 0));
  return { nodes, edges };
}

function Card({ data, selected }: NodeProps<Node<CardData>>) {
  const { node, done, total, who } = data;
  const pct = total ? Math.round((done * 100) / total) : 0;
  return (
    <div className={`node k-${node.kind}${node.is_key_point ? " key" : ""}${selected ? " sel" : ""}`} style={{ width: W }}>
      <Handle type="target" position={Position.Left} />
      <div className="t"><i className={`dot s-${node.status}`} aria-label={STATUS_LABEL[node.status]} />{node.title}</div>
      <div className="m">
        {node.kind === "jalon" ? "◆ " : ""}{total ? `${done}/${total} · ${pct} %` : STATUS_LABEL[node.status]}
        {who && <span className="who-tag"> · {who}</span>}
      </div>
      {total > 0 && <div className="bar"><b style={{ width: `${pct}%` }} /></div>}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { card: Card };

export function MindMap({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const { data = [], isPending, error } = useQuery({ queryKey: ["nodes", projectId], queryFn: () => api.nodes(projectId) });
  const directory = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [selected, setSelected] = useState<string | null>(null);
  const graph = useMemo(() => {
    const names = new Map((directory.data ?? []).map((p: Person) => [p.id, p.display_name]));
    return layout(data, names);
  }, [data, directory.data]);
  const addPhase = useMutation({
    mutationFn: () => api.addNode(projectId, { parent_id: null, kind: "phase", title: "Nouvelle phase" }),
    onSuccess: (n) => { qc.invalidateQueries({ queryKey: ["nodes", projectId] }); setSelected(n.id); },
  });

  if (isPending) return <p>Chargement de la carte…</p>;
  if (error) return <p className="err">Impossible de charger la carte : {error.message}</p>;

  const current = data.find((n) => n.id === selected) ?? null;
  return (
    <div className="mapwrap">
      <div className="card map">
        {data.length === 0 ? (
          <div className="empty">
            <p>La carte est vide. Commencez par une première phase.</p>
            <button className="btn" onClick={() => addPhase.mutate()}>Ajouter une phase</button>
          </div>
        ) : (
          <ReactFlow nodes={graph.nodes} edges={graph.edges} nodeTypes={nodeTypes} fitView
            nodesDraggable={false} nodesConnectable={false} onNodeClick={(_, n) => setSelected(n.id)}
            proOptions={{ hideAttribution: true }}>
            <Background gap={24} />
            <Controls showInteractive={false} />
          </ReactFlow>
        )}
      </div>
      {current ? <NodePanel projectId={projectId} node={current} all={data} onSelect={setSelected} />
        : <aside className="card panel"><p>Sélectionnez un nœud pour voir son détail et sa check-list.</p>
          {data.length > 0 && <button className="btn ghost" onClick={() => addPhase.mutate()}>Ajouter une phase</button>}</aside>}
    </div>
  );
}
