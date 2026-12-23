import '@xyflow/react/dist/style.css';

import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  useReactFlow,
  ReactFlowProvider,
  type NodeProps,
} from '@xyflow/react';
import type { UseQueryResult } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';

import { LOOK } from '@/features/cases/colours';
import { HelpContent } from '@/features/cases/QuestionHelp';
import { cn } from '@/lib/utils';

import type { Schemas } from '@/api/client';

import { buildFlow, routeIds, type BoxNode, type Flowchart, type Route } from './flow';

const BOX: Record<string, string> = {
  area: 'border-0 bg-transparent text-[15px] font-bold text-muted-foreground shadow-none',
  start: 'bg-gray-900 text-white border-gray-900 font-semibold text-center',
  class: 'border-l-[6px]',
  tier: 'text-sm font-bold p-3.5 text-center border-2',
};
function Box({ data }: NodeProps<BoxNode>) {
  const has = (c: string) => data.classes.includes(c);
  const look = data.colour ? LOOK[data.colour] : undefined;
  return (
    <div
      title={data.title}
      className={cn(
        'relative w-60 rounded-[10px] border border-gray-300 bg-white px-2.5 py-2 text-[12.5px]',
        BOX[data.kind],
        data.kind === 'class' && look?.edge,
        data.kind === 'tier' && look?.tier,
        has('gate') && 'border-2 font-semibold',
        has('dim') && 'opacity-30',
        has('visited') && 'border-[#0B6E4F] shadow-[0_0_0_3px_rgba(11,110,79,.18)]',
        has('visited') && has('unsure') && 'border-[#f0d27a] shadow-[0_0_0_3px_rgba(254,200,75,.35)]',
        has('found') && cn(look?.found, 'font-semibold shadow-[0_0_0_3px_rgba(0,0,0,.08)]'),
        has('possible') && 'border-dashed',
        has('reached') && look?.pill,
        has('focus') && 'outline-3 outline-offset-2 outline-gray-900',
      )}
    >
      <Handle type="target" position={Position.Top} id="top" />
      <Handle type="target" position={Position.Left} id="left" />
      {data.step != null && (
        <span className="bg-primary absolute -top-2 -left-2 grid size-5 place-items-center rounded-full text-[10px] font-bold text-white">
          {data.step}
        </span>
      )}
      <div>{data.label}</div>
      {data.answer && (
        <div
          className={cn(
            'mt-1 inline-block rounded px-1.5 text-[11.5px] font-semibold',
            data.answerTone === 'bad'
              ? 'bg-danger-bg text-destructive'
              : data.answerTone === 'unsure'
                ? 'bg-warning-bg text-warning'
                : 'bg-muted',
          )}
        >
          {data.answer}
        </div>
      )}
      <Handle type="source" position={Position.Bottom} id="bottom" />
      <Handle type="source" position={Position.Right} id="right" />
    </div>
  );
}
const nodeTypes = { box: Box };

type Props = {
  chart: UseQueryResult<Flowchart>;
  path: Route;
  /** Where each question comes from, by its id. */
  help?: Record<string, Schemas['QuestionHelp']>;
};

function NodeInfo({ id, chart, path, help }: Props & { id: string }) {
  const n = chart.data?.nodes.find((x) => x.id === id);
  if (!n) return null;
  const step = path.steps.find((s) => `q:${s.sign}` === id);
  const h = n.kind === 'question' ? help?.[id.slice(2)] : undefined;
  return (
    <aside
      aria-label="Selected"
      className="bg-card absolute top-3 right-3 z-10 max-h-[calc(100%-24px)] w-[320px] overflow-y-auto rounded-xl border p-3 text-[12.5px] shadow-lg"
    >
      <p className="text-muted-foreground text-[11px] font-bold tracking-wider uppercase">Selected</p>
      <b className="text-sm">{n.label}</b>
      {n.clinical && <p className="text-muted-foreground">Clinical term: {n.clinical}</p>}
      {n.page && <p className="text-muted-foreground">{n.page}</p>}
      {step ? (
        <p className="mt-2">
          Answer: <b>{step.answer}</b>
          <span className="text-muted-foreground block">{step.how}</span>
          {step.quote && <span className="text-muted-foreground block italic">“{step.quote}”</span>}
        </p>
      ) : (
        n.kind === 'question' && <p className="text-muted-foreground mt-2">Not asked in this conversation.</p>
      )}
      {h && (
        <>
          <p className="text-muted-foreground mt-3 mb-1 text-[11px] font-bold tracking-wider uppercase">
            Where this comes from
          </p>
          <HelpContent help={h} compact />
        </>
      )}
    </aside>
  );
}

/** A small chart fits on the screen, and the overview map would only cover its results. */
const MAP_FROM = 40;

function Chart({ chart, path, help }: Props) {
  const [focus, setFocus] = useState<string | null>(null);
  const flow = useReactFlow();
  const { nodes, edges } = useMemo(
    () => (chart.data ? buildFlow(chart.data, path, focus) : { nodes: [], edges: [] }),
    [chart.data, path, focus],
  );
  const route = useMemo(() => routeIds(path).join(','), [path]);

  // Zoom to this case's route rather than the whole chart.
  useEffect(() => {
    if (!nodes.length) return;
    const ids = route.split(',');
    const t = setTimeout(() => {
      void flow.fitView({ nodes: ids.map((id) => ({ id })), padding: 0.15, duration: 300 });
    }, 50);
    return () => clearTimeout(t);
  }, [route, nodes.length, flow]);

  if (chart.isError)
    return (
      <p role="alert" className="text-destructive p-4">
        {chart.error.message}
      </p>
    );
  return (
    <>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        minZoom={0.15}
        maxZoom={1.6}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => setFocus(n.id)}
        onPaneClick={() => setFocus(null)}
      >
        <Background gap={22} color="#e5e7eb" />
        <Controls showInteractive={false} />
        {nodes.length > MAP_FROM && (
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => {
              const c = (n.data as BoxNode['data']).classes;
              return c.includes('visited') ? '#0B6E4F' : c.includes('found') ? '#dc8a06' : '#e5e7eb';
            }}
          />
        )}
      </ReactFlow>
      {focus && <NodeInfo id={focus} chart={chart} path={path} help={help} />}
    </>
  );
}

/** A case drawn on the whole of its chatbot's chart. `unsure`: what an answer nobody was sure of is called. */
export function PathPane({ unsure = 'Not sure', ...drawn }: Props & { unsure?: string }) {
  return (
    <div className="relative h-[calc(100vh-260px)] min-h-[420px] rounded-xl border bg-white">
      <ReactFlowProvider>
        <Chart {...drawn} />
      </ReactFlowProvider>
      <div
        aria-hidden="true"
        className="text-muted-foreground absolute bottom-3 left-14 flex gap-3 rounded-md bg-white/90 px-2 py-1 text-[11.5px]"
      >
        <span className="flex items-center gap-1">
          <i className="bg-primary size-2.5 rounded-sm" />
          Asked
        </span>
        <span className="flex items-center gap-1">
          <i className="size-2.5 rounded-sm bg-[#dc8a06]" />
          {unsure}
        </span>
        <span className="flex items-center gap-1">
          <i className="size-2.5 rounded-sm border-2 border-dashed border-gray-400" />
          Possible
        </span>
        <span className="flex items-center gap-1">
          <i className="size-2.5 rounded-sm bg-gray-200" />
          Not needed
        </span>
      </div>
    </div>
  );
}
