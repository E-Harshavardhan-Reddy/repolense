import { useMemo, useState } from 'react'
import dagre from '@dagrejs/dagre'
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { CircleHelp, FileCode2, Network } from 'lucide-react'

const EMPTY_ARRAY = []
const MODULE_NODE_WIDTH = 250
const MODULE_NODE_HEIGHT = 76

function ModuleNode({ data }) {
  return (
    <div className={`module-node${data.isEntryPoint ? ' module-node-entry' : ''}`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <span className="module-node-icon"><FileCode2 size={15} /></span>
      <span className="module-node-copy">
        <strong title={data.name}>{data.name}</strong>
        <small title={data.path}>{data.path}</small>
      </span>
      {data.isEntryPoint && <span className="module-node-badge">Entry</span>}
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  )
}

const moduleNodeTypes = { module: ModuleNode }

function buildArchitectureGraph(pythonFiles, entryPoints, imports) {
  const modulePaths = new Set(pythonFiles.filter((path) => typeof path === 'string'))
  entryPoints.forEach(({ path }) => {
    if (typeof path === 'string') modulePaths.add(path)
  })
  imports.forEach(({ source, target }) => {
    if (typeof source === 'string') modulePaths.add(source)
    if (typeof target === 'string') modulePaths.add(target)
  })

  const layout = new dagre.graphlib.Graph({ multigraph: true })
  layout.setDefaultEdgeLabel(() => ({}))
  layout.setGraph({
    rankdir: 'LR',
    nodesep: 36,
    ranksep: 100,
    marginx: 30,
    marginy: 30,
  })

  const entryPointPaths = new Set(entryPoints.map(({ path }) => path))
  const nodes = [...modulePaths].sort().map((path) => {
    const name = path.split('/').pop().replace(/\.py$/, '')
    layout.setNode(path, { width: MODULE_NODE_WIDTH, height: MODULE_NODE_HEIGHT })
    return {
      id: path,
      type: 'module',
      position: { x: 0, y: 0 },
      data: { name, path, isEntryPoint: entryPointPaths.has(path) },
    }
  })

  const edges = imports
    .filter(({ source, target }) => modulePaths.has(source) && modulePaths.has(target))
    .map((edge, index) => ({
      id: `import-${index}-${edge.source}-${edge.target}-${edge.line}`,
      source: edge.source,
      target: edge.target,
      type: 'smoothstep',
      markerEnd: { type: MarkerType.ArrowClosed, color: '#8b84dc' },
      style: { stroke: '#8b84dc', strokeWidth: 1.4 },
    }))

  edges.forEach((edge) => {
    layout.setEdge(edge.source, edge.target, {}, edge.id)
  })
  dagre.layout(layout)

  return {
    nodes: nodes.map((node) => {
      const { x, y } = layout.node(node.id)
      return {
        ...node,
        position: {
          x: x - MODULE_NODE_WIDTH / 2,
          y: y - MODULE_NODE_HEIGHT / 2,
        },
      }
    }),
    edges,
  }
}

function ModuleRelationshipGroup({ title, relationships, relatedPath }) {
  return (
    <section className="module-relationship-group">
      <h4>{title}<span>{relationships.length}</span></h4>
      {relationships.length ? (
        <ul className="module-relation-list">
          {relationships.map((edge, index) => (
            <li key={`${edge.source}-${edge.target}-${edge.line}-${index}`}>
              <code title={relatedPath(edge)}>{relatedPath(edge)}</code>
              <small>import {edge.import} · L{edge.line}</small>
            </li>
          ))}
        </ul>
      ) : (
        <p className="module-no-relationships">No relationships found.</p>
      )}
    </section>
  )
}

export default function ArchitectureGraph({ architecture, pythonAnalysis }) {
  const edges = architecture.internal_imports || EMPTY_ARRAY
  const entryPoints = architecture.entry_points || EMPTY_ARRAY
  const pythonFiles = useMemo(
    () => Object.keys(pythonAnalysis || {}),
    [pythonAnalysis],
  )
  const graph = useMemo(
    () => buildArchitectureGraph(pythonFiles, entryPoints, edges),
    [pythonFiles, entryPoints, edges],
  )
  const [selection, setSelection] = useState(null)
  const selectedPath = selection?.architecture === architecture ? selection.path : ''
  const selectedNode = graph.nodes.find((node) => node.id === selectedPath)
  const incomingEdges = edges.filter((edge) => edge.target === selectedPath)
  const outgoingEdges = edges.filter((edge) => edge.source === selectedPath)

  return (
    <div className="architecture-graph-layout">
      <article className="surface-card architecture-visual-card">
        <div className="architecture-graph-heading">
          <div>
            <span className="eyebrow">MODULE MAP</span>
            <h3>Python modules</h3>
          </div>
          <span className="graph-module-count">{graph.nodes.length} modules</span>
        </div>
        {graph.nodes.length ? (
          <div className="architecture-flow">
            <ReactFlow
              nodes={graph.nodes}
              edges={graph.edges}
              nodeTypes={moduleNodeTypes}
              fitView
              fitViewOptions={{ padding: 0.12, minZoom: 0.04, maxZoom: 1.15 }}
              minZoom={0.04}
              maxZoom={2}
              nodesDraggable={false}
              nodesConnectable={false}
              onNodeClick={(_, node) => setSelection({ architecture, path: node.id })}
              onPaneClick={() => setSelection(null)}
            >
              <Background color="#e7eaf3" gap={22} size={1} />
              <Controls position="bottom-left" />
            </ReactFlow>
          </div>
        ) : (
          <div className="architecture-flow-empty">
            <Network size={20} />
            <strong>No Python modules found</strong>
            <p>This repository has no analyzed Python source files to display.</p>
          </div>
        )}
      </article>

      <aside className="surface-card module-details-card">
        <div className="module-details-heading">
          <span className="eyebrow">MODULE DETAILS</span>
          <h3>{selectedNode ? selectedNode.data.name : 'Select a module'}</h3>
        </div>
        {selectedNode ? (
          <>
            <code className="module-detail-path">{selectedNode.data.path}</code>
            {selectedNode.data.isEntryPoint && (
              <span className="module-entry-label">Entry-point candidate</span>
            )}
            <ModuleRelationshipGroup
              title="Imports"
              relationships={outgoingEdges}
              relatedPath={(edge) => edge.target}
            />
            <ModuleRelationshipGroup
              title="Imported by"
              relationships={incomingEdges}
              relatedPath={(edge) => edge.source}
            />
          </>
        ) : (
          <div className="module-selection-hint">
            <CircleHelp size={17} />
            <p>Choose a node to inspect its imports and dependents.</p>
          </div>
        )}
      </aside>
    </div>
  )
}
