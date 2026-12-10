import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import dagre from "@dagrejs/dagre";
import { Search } from "lucide-react";
import { Handle, Position } from "@xyflow/react";
import { api } from "../api";
import { Badge, Spinner } from "./ui";
import { componentIcon, prettyType, statusTone } from "../lib/format";

type Props = {
  environmentId: string;
  selectedId?: string | null;
  onSelect?: (id: string | null) => void;
  highlightIds?: Set<string>;
  failureIds?: Set<string>;
  affected?: boolean;
  height?: number;
};

const NODE_WIDTH = 176;
const NODE_HEIGHT = 72;

function layout(nodes: Node[], edges: Edge[], direction: "TB" | "LR" = "TB") {
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({ rankdir: direction, nodesep: 42, ranksep: 78, marginx: 24, marginy: 24 });
  nodes.forEach((node) => graph.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT }));
  edges.forEach((edge) => graph.setEdge(edge.source, edge.target));
  dagre.layout(graph);
  return nodes.map((node) => {
    const position = graph.node(node.id);
    return {
      ...node,
      position: {
        x: position.x - NODE_WIDTH / 2,
        y: position.y - NODE_HEIGHT / 2,
      },
    };
  });
}

function InfraNode({ data }: any) {
  const status = data.status as string;
  const ring =
    status === "healthy"
      ? "ring-success/40"
      : status === "degraded"
      ? "ring-warning/40"
      : status === "unavailable"
      ? "ring-danger/40"
      : "ring-border";
  const isFailure = data.failure;
  const isAffected = data.affected;
  const isSelected = data.selected;
  const direction = (data.direction as "TB" | "LR") || "TB";
  return (
    <div className="relative">
      <Handle type="target" position={direction === "LR" ? Position.Left : Position.Top} style={{ opacity: 0 }} />
      <Handle type="source" position={direction === "LR" ? Position.Right : Position.Bottom} style={{ opacity: 0 }} />
      <div
      className={`flex h-[72px] w-[176px] flex-col justify-between rounded-sm border bg-panel px-3 py-2 transition-colors duration-150 hover:border-borderStrong ${
        isFailure
          ? "border-danger bg-danger/10 ring-2 ring-danger"
          : isAffected
          ? "border-warning/60 bg-warning/5 ring-1 ring-warning/40"
          : isSelected
          ? "border-accent ring-2 ring-accent/60"
          : "border-border"
      } ${ring}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="rounded-md bg-elevated px-1.5 py-0.5 text-[10px] font-semibold text-muted">
          {componentIcon(data.type)}
        </span>
        <span className={`h-2 w-2 rounded-full ${status === "healthy" ? "bg-success" : status === "degraded" ? "bg-warning" : status === "unavailable" ? "bg-danger" : "bg-muted"}`} />
      </div>
      <div className="truncate text-xs font-semibold text-slate-100">{data.label}</div>
      <div className="flex items-center justify-between text-[10px] text-muted">
        <span className="truncate">{prettyType(data.type)}</span>
        <span className="uppercase">{data.criticality}</span>
      </div>
    </div>
    </div>
  );
}

const nodeTypes = { infra: InfraNode };

export default function TopologyGraph({
  environmentId,
  selectedId,
  onSelect,
  highlightIds,
  failureIds,
  height = 640,
}: Props) {
  const [graph, setGraph] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [direction, setDirection] = useState<"TB" | "LR">("TB");
  const [typeFilter, setTypeFilter] = useState("");
  const [criticalityFilter, setCriticalityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .get(`/graph?environment_id=${environmentId}`)
      .then((data) => {
        if (!active) return;
        setGraph(data);
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [environmentId]);

  const visible = useMemo(() => {
    if (!graph) return { nodes: [], edges: [] };
    const highlight = highlightIds || new Set<string>();
    const failures = failureIds || new Set<string>();
    const filteredNodes = graph.nodes.filter((node: any) => {
      if (typeFilter && node.type !== typeFilter) return false;
      if (criticalityFilter && node.criticality !== criticalityFilter) return false;
      if (statusFilter && node.status !== statusFilter) return false;
      if (search && !node.name.toLowerCase().includes(search.toLowerCase())) return false;
      return true;
    });
    const visibleIds = new Set(filteredNodes.map((n: any) => n.id));
    const filteredEdges = graph.edges.filter(
      (edge: any) => visibleIds.has(edge.source) && visibleIds.has(edge.target)
    );
    const flowNodes: Node[] = filteredNodes.map((node: any) => ({
      id: node.id,
      type: "infra",
      data: {
        label: node.name,
        type: node.type,
        status: node.status,
        criticality: node.criticality,
        selected: node.id === selectedId,
        affected: highlight.has(node.id),
        failure: failures.has(node.id),
        direction,
      },
      position: { x: 0, y: 0 },
    }));
    const flowEdges: Edge[] = filteredEdges.map((edge: any) => {
      const isAffected =
        highlight.has(edge.source) && (highlight.has(edge.target) || failures.has(edge.target));
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        label: edge.group_key,
        animated: isAffected,
        style: {
          stroke: isAffected ? "#f59e0b" : "#3a3a55",
          strokeWidth: isAffected ? 2.4 : 1.2,
        },
        labelStyle: { fill: "#8b8ba5", fontSize: 10 },
        labelBgStyle: { fill: "#11111d", fillOpacity: 0.9 },
      };
    });
    return { nodes: layout(flowNodes, flowEdges, direction), edges: flowEdges };
  }, [graph, typeFilter, criticalityFilter, statusFilter, search, selectedId, highlightIds, failureIds, direction]);

  useEffect(() => {
    setNodes(visible.nodes);
    setEdges(visible.edges);
  }, [visible, setNodes, setEdges]);

  const onNodeClick = useCallback(
    (_event: any, node: Node) => {
      onSelect?.(node.id);
    },
    [onSelect]
  );

  if (loading) return <div className="flex h-full items-center justify-center"><Spinner label="Loading topology" /></div>;
  if (error) return <div className="rounded-lg border border-danger/40 bg-danger/10 p-4 text-sm text-danger">{error}</div>;
  if (!graph) return null;

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search components"
            className="input w-52 pl-9"
          />
        </div>
        <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} className="input w-40">
          <option value="">All types</option>
          {Array.from(new Set(graph.nodes.map((n: any) => n.type))).sort().map((type: any) => (
            <option key={type} value={type}>
              {prettyType(type)}
            </option>
          ))}
        </select>
        <select value={criticalityFilter} onChange={(e) => setCriticalityFilter(e.target.value)} className="input w-36">
          <option value="">All criticality</option>
          {["low", "medium", "high", "critical"].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input w-36">
          <option value="">All status</option>
          {["healthy", "degraded", "unavailable", "maintenance", "unknown"].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => setDirection((value) => (value === "TB" ? "LR" : "TB"))}
            className="btn-secondary"
          >
            Layout: {direction === "TB" ? "Top-down" : "Left-right"}
          </button>
          <Badge tone="neutral">{nodes.length} nodes · {edges.length} edges</Badge>
        </div>
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-surface/60" style={{ height }}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          nodeTypes={nodeTypes}
          fitView
          minZoom={0.2}
          maxZoom={1.8}
        >
          <Background color="#26263a" gap={24} size={1} />
          <Controls />
          <MiniMap nodeColor="#7c6cff" maskColor="rgba(10,10,18,0.7)" />
        </ReactFlow>
      </div>
    </div>
  );
}
