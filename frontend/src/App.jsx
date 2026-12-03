import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowDownRight,
  ArrowRight,
  Braces,
  Boxes,
  Check,
  CircleHelp,
  Clock3,
  Code2,
  Database,
  ExternalLink,
  FileCode2,
  GitBranch,
  GitFork,
  Layers3,
  LoaderCircle,
  Network,
  Package,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
  Terminal,
  Waypoints,
  Zap,
} from 'lucide-react'
import './App.css'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
const ArchitectureGraph = lazy(() => import('./ArchitectureGraph.jsx'))

const TABS = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'architecture', label: 'Architecture', icon: Network },
  { id: 'dependencies', label: 'Dependencies', icon: Package },
  { id: 'python', label: 'Python files', icon: FileCode2 },
  { id: 'database', label: 'Database', icon: Database },
]

const LANGUAGE_COLORS = {
  Python: '#a78bfa',
  JavaScript: '#f5c451',
  TypeScript: '#59a6ff',
  HTML: '#f07b4f',
  CSS: '#49a9d8',
  Shell: '#6ecf9a',
  Go: '#5cc6d0',
  Rust: '#e38b5d',
  Java: '#ed786b',
  Ruby: '#ec697b',
}

const EXAMPLE_REPOS = [
  { label: 'psf / requests', url: 'https://github.com/psf/requests' },
  { label: 'fastapi / fastapi', url: 'https://github.com/fastapi/fastapi' },
  { label: 'pallets / flask', url: 'https://github.com/pallets/flask' },
]

function validateRepositoryUrl(value) {
  let url
  try {
    url = new URL(value.trim())
  } catch {
    return 'Enter a valid GitHub repository URL.'
  }

  if (
    url.protocol !== 'https:' ||
    url.hostname.toLowerCase() !== 'github.com' ||
    url.username ||
    url.password ||
    url.port ||
    url.search ||
    url.hash
  ) {
    return 'Use a clean https://github.com/owner/repository URL.'
  }

  const parts = url.pathname.split('/').filter(Boolean)
  if (parts.length !== 2 || parts.some((part) => part === '.' || part === '..')) {
    return 'The URL must point directly to a repository: /owner/repository.'
  }

  return null
}

function getApiError(response, payload) {
  const detail = typeof payload?.detail === 'string' ? payload.detail : ''
  if (response.status === 503) {
    return {
      title: 'GitHub is rate-limiting requests',
      message: detail || 'Wait a little and try the analysis again.',
    }
  }
  if (response.status === 403) {
    return {
      title: 'GitHub denied access',
      message: detail || 'Check that the repository is public and try again.',
    }
  }
  if (response.status === 400) {
    return {
      title: 'This repository could not be analyzed',
      message: detail || 'Check the repository URL and try again.',
    }
  }
  if (response.status >= 500) {
    return {
      title: 'The analysis service had a problem',
      message: detail || 'The backend could not complete this request.',
    }
  }
  return {
    title: 'The request failed',
    message: detail || `The server returned HTTP ${response.status}.`,
  }
}

function formatNumber(value) {
  return new Intl.NumberFormat().format(Number(value) || 0)
}

function formatPercentage(value) {
  const percentage = Number(value) || 0
  return percentage > 0 && percentage < 0.05
    ? '<0.1%'
    : `${percentage.toFixed(1)}%`
}

function confidenceLabel(confidence) {
  if (!confidence || confidence === 'none') return 'No evidence'
  return `${confidence[0].toUpperCase()}${confidence.slice(1)} confidence`
}

function EmptyState({ icon: Icon = CircleHelp, title, children }) {
  return (
    <div className="empty-state">
      <span className="empty-state-icon"><Icon size={20} /></span>
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}

function SectionHeading({ eyebrow, title, action }) {
  return (
    <div className="section-heading">
      <div>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h2>{title}</h2>
      </div>
      {action}
    </div>
  )
}

function StatCard({ icon: Icon, label, value, detail, tone = 'violet' }) {
  return (
    <article className="stat-card">
      <span className={`stat-icon stat-icon-${tone}`}><Icon size={17} /></span>
      <div className="stat-copy">
        <span className="stat-label">{label}</span>
        <strong>{value}</strong>
        {detail && <span className="stat-detail">{detail}</span>}
      </div>
    </article>
  )
}

function ConfidenceBadge({ confidence }) {
  const level = confidence || 'none'
  return (
    <span className={`confidence-badge confidence-${level}`}>
      <span />
      {confidenceLabel(level)}
    </span>
  )
}

function WelcomePanel() {
  return (
    <section className="welcome-panel">
      <div className="welcome-orbit orbit-one" />
      <div className="welcome-orbit orbit-two" />
      <div className="welcome-content">
        <span className="welcome-icon"><Waypoints size={24} /></span>
        <span className="eyebrow">YOUR REPOSITORY, DECODED</span>
        <h2>Start with any public<br />Python repository.</h2>
        <p>
          Get a clear map of its structure, dependencies, entry points and
          database evidence — all from a single URL.
        </p>
        <div className="welcome-features">
          <span><Check size={14} /> Static analysis</span>
          <span><Check size={14} /> No data stored</span>
          <span><Check size={14} /> No GitHub login</span>
        </div>
        <div className="welcome-flow">
          <span><GitBranch size={16} /> Repository</span>
          <ArrowRight size={16} />
          <span><Sparkles size={16} /> Insights</span>
        </div>
      </div>
    </section>
  )
}

function LoadingPanel({ repoName }) {
  return (
    <section className="loading-panel" aria-live="polite">
      <span className="loading-icon"><LoaderCircle size={25} /></span>
      <div>
        <span className="eyebrow">ANALYSIS IN PROGRESS</span>
        <h2>Mapping {repoName || 'repository'}…</h2>
        <p>Fetching source, resolving imports and reviewing project metadata.</p>
      </div>
      <div className="loading-steps">
        <span><i /> Reading repository tree</span>
        <span><i /> Analyzing Python source</span>
        <span><i /> Building architecture map</span>
      </div>
    </section>
  )
}

function ErrorPanel({ error, onRetry }) {
  return (
    <section className="error-panel" role="alert">
      <span className="error-icon"><AlertCircle size={21} /></span>
      <div className="error-copy">
        <strong>{error.title}</strong>
        <p>{error.message}</p>
      </div>
      <button className="button button-quiet" type="button" onClick={onRetry}>
        Try again
      </button>
    </section>
  )
}

function LanguageCard({ languages }) {
  const entries = Object.entries(languages || {})
    .filter(([, percentage]) => Number(percentage) > 0)
    .sort((a, b) => Number(b[1]) - Number(a[1]))
  const total = entries.reduce((sum, [, percentage]) => sum + Number(percentage), 0)

  return (
    <article className="surface-card language-card">
      <SectionHeading eyebrow="CODE COMPOSITION" title="Languages" />
      {entries.length ? (
        <>
          <div className="language-bar" aria-label="Language distribution">
            {entries.map(([language, percentage]) => (
              <span
                key={language}
                title={`${language}: ${percentage}%`}
                style={{
                  width: `${Math.min(Number(percentage), 100)}%`,
                  background: LANGUAGE_COLORS[language] || '#8491a8',
                }}
              />
            ))}
          </div>
          <div className="language-list">
            {entries.slice(0, 6).map(([language, percentage]) => (
              <div className="language-row" key={language}>
                <span className="language-name">
                  <i style={{ background: LANGUAGE_COLORS[language] || '#8491a8' }} />
                  {language}
                </span>
                <strong>{formatPercentage(percentage)}</strong>
              </div>
            ))}
          </div>
          {total > 0 && total < 99 && (
            <p className="muted-note">Percentages are based on GitHub language statistics.</p>
          )}
        </>
      ) : (
        <EmptyState icon={Code2} title="No language data available">
          GitHub did not return language statistics for this repository.
        </EmptyState>
      )}
    </article>
  )
}

function EntryPointList({ entryPoints, compact = false }) {
  const visible = compact ? entryPoints.slice(0, 4) : entryPoints
  if (!entryPoints.length) {
    return (
      <EmptyState icon={Terminal} title="No entry points detected">
        Static filename and main-guard heuristics did not identify a likely start file.
      </EmptyState>
    )
  }

  return (
    <div className="entry-list">
      {visible.map((entry) => (
        <div className="entry-row" key={entry.path}>
          <span className="entry-file-icon"><FileCode2 size={16} /></span>
          <div className="entry-copy">
            <code>{entry.path}</code>
            <span>{entry.evidence?.join(' · ') || 'Candidate entry point'}</span>
          </div>
          <span className={`confidence-pill confidence-${entry.confidence || 'medium'}`}>
            {entry.confidence || 'medium'}
          </span>
        </div>
      ))}
      {compact && entryPoints.length > visible.length && (
        <span className="muted-note">+{entryPoints.length - visible.length} more candidates</span>
      )}
    </div>
  )
}

function OverviewTab({ analysis, stats }) {
  const architecture = analysis.architecture || {}
  const summary = analysis.file_summary || {}

  return (
    <div className="tab-content">
      <div className="stats-grid">
        <StatCard icon={FileCode2} label="Python files" value={formatNumber(analysis.files_analyzed)} detail="successfully parsed" />
        <StatCard icon={Network} label="Internal connections" value={formatNumber(architecture.summary?.internal_import_relationships)} detail="import relationships" tone="blue" />
        <StatCard icon={Braces} label="Functions" value={formatNumber(stats.functions)} detail={`${formatNumber(stats.classes)} classes`} tone="amber" />
        <StatCard icon={Package} label="Dependencies" value={formatNumber(stats.dependencies)} detail="across all groups" tone="green" />
      </div>

      {analysis.analysis_completeness?.is_partial && (
        <div className="partial-banner">
          <ShieldAlert size={18} />
          <div>
            <strong>Partial analysis</strong>
            <p>{analysis.analysis_completeness.reasons?.join(' ') || 'Some repository files could not be analyzed.'}</p>
          </div>
        </div>
      )}

      <div className="overview-grid">
        <LanguageCard languages={analysis.languages} />
        <article className="surface-card entry-card">
          <SectionHeading
            eyebrow="LIKELY STARTING FILES"
            title="Entry points"
            action={<span className="count-badge">{architecture.entry_points?.length || 0}</span>}
          />
          <EntryPointList entryPoints={architecture.entry_points || []} compact />
        </article>
      </div>

      <div className="summary-strip">
        <div><span>Files in tree</span><strong>{formatNumber(summary.files_discovered)}</strong></div>
        <div><span>Python discovered</span><strong>{formatNumber(summary.python_files_discovered)}</strong></div>
        <div><span>Configurations</span><strong>{formatNumber(summary.important_files_discovered)}</strong></div>
        <div><span>Default branch</span><strong className="branch-value"><GitBranch size={14} />{analysis.repository?.default_branch || '—'}</strong></div>
      </div>
    </div>
  )
}

function ArchitectureTab({ architecture, pythonAnalysis }) {
  const edges = architecture.internal_imports || []

  return (
    <div className="tab-content">
      <div className="architecture-top">
        <div className="architecture-intro">
          <span className="icon-tile blue"><Network size={20} /></span>
          <div>
            <span className="eyebrow">STATIC IMPORT GRAPH</span>
            <h2>How modules connect</h2>
            <p>Only unambiguous imports that resolve to files inside this repository are shown.</p>
          </div>
        </div>
        <div className="architecture-number">
          <strong>{formatNumber(edges.length)}</strong>
          <span>relationships</span>
        </div>
      </div>

      <article className="surface-card">
        <SectionHeading
          eyebrow="CANDIDATE STARTING FILES"
          title="Entry points"
          action={<span className="count-badge">{architecture.entry_points?.length || 0}</span>}
        />
        <EntryPointList entryPoints={architecture.entry_points || []} />
      </article>

      <Suspense fallback={<div className="architecture-flow-loading">Loading interactive graph...</div>}>
        <ArchitectureGraph
          architecture={architecture}
          pythonAnalysis={pythonAnalysis}
        />
      </Suspense>

      <article className="surface-card import-card">
        <SectionHeading
          eyebrow="INTERNAL MODULE LINKS"
          title="Import relationships"
          action={<span className="count-badge">{edges.length}</span>}
        />
        {edges.length ? (
          <div className="relationship-list">
            {edges.map((edge, index) => (
              <div className="relationship-row" key={`${edge.source}-${edge.line}-${index}`}>
                <code className="path-code">{edge.source}</code>
                <span className="relationship-arrow"><ArrowRight size={15} /></span>
                <code className="path-code">{edge.target}</code>
                <span className="relationship-import">import {edge.import}</span>
                <span className="line-number">L{edge.line}</span>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState icon={Network} title="No internal imports found">
            External packages and ambiguous module matches are intentionally excluded.
          </EmptyState>
        )}
      </article>
    </div>
  )
}

function buildDependencyRows(dependencyAnalysis = {}) {
  const rows = []
  for (const [scope, dependencies] of [
    ['Runtime', dependencyAnalysis.runtime || []],
    ['Development', dependencyAnalysis.development || []],
    ['Locked', dependencyAnalysis.locked || []],
    ['Constraints', dependencyAnalysis.constraints || []],
  ]) {
    dependencies.forEach((dependency) => rows.push({ ...dependency, scope }))
  }
  Object.entries(dependencyAnalysis.optional || {}).forEach(([group, dependencies]) => {
    dependencies.forEach((dependency) => {
      rows.push({ ...dependency, scope: `Optional · ${group}` })
    })
  })
  return rows
}

function DependenciesTab({ dependencyAnalysis }) {
  const [query, setQuery] = useState('')
  const rows = useMemo(
    () => buildDependencyRows(dependencyAnalysis),
    [dependencyAnalysis],
  )
  const filteredRows = rows.filter((dependency) => (
    `${dependency.name} ${dependency.source_path} ${dependency.scope}`
      .toLowerCase()
      .includes(query.toLowerCase())
  ))
  const errors = dependencyAnalysis.errors || []

  return (
    <div className="tab-content">
      <div className="dependency-heading">
        <div>
          <span className="eyebrow">DECLARED PROJECT PACKAGES</span>
          <h2>Dependency inventory</h2>
          <p>Declarations stay separate by source and environment group.</p>
        </div>
        <div className="dependency-total"><strong>{formatNumber(rows.length)}</strong><span>declarations</span></div>
      </div>

      {errors.length > 0 && (
        <div className="notice-banner">
          <AlertCircle size={17} />
          <span>{errors.length} dependency file{errors.length === 1 ? '' : 's'} could not be parsed.</span>
        </div>
      )}

      <article className="surface-card dependency-table-card">
        <div className="table-toolbar">
          <div className="table-title"><Package size={17} /><strong>Packages</strong><span>{filteredRows.length}</span></div>
          <label className="search-field">
            <Search size={15} />
            <input
              aria-label="Search dependencies"
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search packages"
              value={query}
            />
          </label>
        </div>
        {filteredRows.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr><th>Package</th><th>Group</th><th>Version</th><th>Declared in</th></tr>
              </thead>
              <tbody>
                {filteredRows.map((dependency, index) => (
                  <tr key={`${dependency.source_path}-${dependency.name}-${dependency.line || index}-${dependency.scope}`}>
                    <td><strong className="package-name">{dependency.name}</strong></td>
                    <td><span className={`scope-pill ${dependency.scope.toLowerCase().startsWith('runtime') ? 'scope-runtime' : ''}`}>{dependency.scope}</span></td>
                    <td><code>{dependency.version_specifier || 'Any version'}</code></td>
                    <td><code className="source-path">{dependency.source_path || '—'}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState icon={Package} title={query ? 'No matching packages' : 'No dependencies found'}>
            {query ? 'Try another package name or source path.' : 'No supported dependency declarations were found in the repository.'}
          </EmptyState>
        )}
      </article>

      {errors.length > 0 && (
        <article className="surface-card parse-errors">
          <SectionHeading eyebrow="PARSER NOTES" title="Configuration issues" />
          {errors.map((error, index) => (
            <div className="issue-row" key={`${error.path}-${index}`}>
              <AlertCircle size={15} />
              <code>{error.path}</code>
              <span>{error.error}</span>
            </div>
          ))}
        </article>
      )}
    </div>
  )
}

function FileAnalysisCard({ title, icon: Icon, children }) {
  return (
    <section className="file-analysis-card">
      <h3><Icon size={16} />{title}</h3>
      {children}
    </section>
  )
}

function PythonTab({ pythonAnalysis }) {
  const paths = Object.keys(pythonAnalysis || {})
  const [selectedPath, setSelectedPath] = useState('')
  const [query, setQuery] = useState('')
  const filteredPaths = paths.filter((path) => path.toLowerCase().includes(query.toLowerCase()))
  const activePath = filteredPaths.includes(selectedPath) ? selectedPath : filteredPaths[0]
  const file = activePath ? pythonAnalysis[activePath] : null

  return (
    <div className="tab-content python-layout">
      <aside className="surface-card file-browser">
        <div className="file-browser-heading">
          <div><span className="eyebrow">SOURCE INVENTORY</span><h2>Python files</h2></div>
          <span className="count-badge">{paths.length}</span>
        </div>
        <label className="search-field file-search">
          <Search size={15} />
          <input
            aria-label="Search Python files"
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Find a file"
            value={query}
          />
        </label>
        <div className="file-list">
          {filteredPaths.map((path) => (
            <button
              className={`file-list-item ${path === activePath ? 'selected' : ''}`}
              key={path}
              onClick={() => setSelectedPath(path)}
              type="button"
            >
              <FileCode2 size={15} />
              <span>{path}</span>
            </button>
          ))}
          {!filteredPaths.length && <span className="file-empty">No files match.</span>}
        </div>
      </aside>

      <div className="surface-card file-detail">
        {file ? (
          <>
            <div className="file-detail-heading">
              <div>
                <span className="eyebrow">FILE ANALYSIS</span>
                <h2><FileCode2 size={18} />{activePath}</h2>
              </div>
              {file.success ? <span className="parsed-pill"><Check size={13} /> Parsed</span> : <span className="failed-pill">Syntax issue</span>}
            </div>
            {file.success ? (
              <>
                <div className="file-metrics">
                  <span><Braces size={15} />{file.summary?.total_functions || 0} functions</span>
                  <span><Boxes size={15} />{file.summary?.total_classes || 0} classes</span>
                  <span><Network size={15} />{file.summary?.total_imports || 0} imports</span>
                  <span><Zap size={15} />{file.summary?.total_api_routes || 0} routes</span>
                </div>
                <div className="file-analysis-grid">
                  <FileAnalysisCard title="Functions" icon={Braces}>
                    {file.functions?.length ? file.functions.map((fn, index) => (
                      <div className="symbol-row" key={`${fn.name}-${fn.line}-${index}`}>
                        <div><code>{fn.name}({fn.arguments?.join(', ') || ''})</code>{fn.class_name && <span className="symbol-owner">{fn.class_name}</span>}</div>
                        <span className="line-number">L{fn.line}</span>
                      </div>
                    )) : <p className="small-empty">No functions detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="Classes" icon={Boxes}>
                    {file.classes?.length ? file.classes.map((cls, index) => (
                      <div className="symbol-row" key={`${cls.name}-${cls.line}-${index}`}>
                        <div><code>{cls.name}</code><span className="symbol-owner">{cls.methods?.length || 0} methods</span></div>
                        <span className="line-number">L{cls.line}</span>
                      </div>
                    )) : <p className="small-empty">No classes detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="API routes" icon={Waypoints}>
                    {file.api_routes?.length ? file.api_routes.map((route, index) => (
                      <div className="symbol-row" key={`${route.method}-${route.path}-${index}`}>
                        <div><span className={`method-pill method-${route.method.toLowerCase()}`}>{route.method}</span><code>{route.path}</code></div>
                        <span className="line-number">L{route.line}</span>
                      </div>
                    )) : <p className="small-empty">No API routes detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="Imports" icon={Network}>
                    {file.imports?.length ? file.imports.map((item, index) => (
                      <div className="symbol-row" key={`${item.module}-${item.line}-${index}`}>
                        <code>{item.type === 'from_import' ? `from ${item.module} import ${item.name}` : `import ${item.module}`}</code>
                        <span className="line-number">L{item.line}</span>
                      </div>
                    )) : <p className="small-empty">No imports detected.</p>}
                  </FileAnalysisCard>
                </div>
              </>
            ) : (
              <div className="syntax-warning">
                <AlertCircle size={17} />
                <div><strong>Could not parse this file</strong><p>{file.error}</p></div>
                {file.error_line && <span className="line-number">L{file.error_line}</span>}
              </div>
            )}
          </>
        ) : (
          <EmptyState icon={FileCode2} title={paths.length ? 'No matching files' : 'No Python files analyzed'}>
            {paths.length ? 'Change your search to see source files.' : 'The repository did not contain Python source files in the analysis set.'}
          </EmptyState>
        )}
      </div>
    </div>
  )
}

function EvidenceGroup({ title, icon: Icon, records, emptyText }) {
  return (
    <article className="surface-card evidence-card">
      <SectionHeading
        eyebrow="STATIC EVIDENCE"
        title={title}
        action={<span className="count-badge">{records.length}</span>}
      />
      {records.length ? (
        <div className="evidence-list">
          {records.map((record, index) => (
            <div className="evidence-row" key={`${record.name}-${index}`}>
              <span className="evidence-icon"><Icon size={16} /></span>
              <div className="evidence-copy">
                <strong>{record.name}</strong>
                <span>{record.evidence?.map((evidence) => evidence.source_path).filter(Boolean).join(', ') || 'Source evidence'}</span>
              </div>
              <ConfidenceBadge confidence={record.confidence} />
            </div>
          ))}
        </div>
      ) : (
        <EmptyState icon={Icon} title={emptyText} />
      )}
    </article>
  )
}

function DatabaseTab({ database }) {
  const technologies = database.database_technologies || []
  const libraries = database.detected_libraries || []
  const drivers = database.database_drivers || []
  const migrations = database.migration_tools || []
  const configurations = database.database_configuration || []

  return (
    <div className="tab-content">
      <div className="database-status">
        <div className="database-status-icon"><Database size={22} /></div>
        <div className="database-status-copy">
          <span className="eyebrow">DATABASE SIGNALS</span>
          <h2>{technologies.length ? `${technologies.length} database ${technologies.length === 1 ? 'technology' : 'technologies'} identified` : 'No database technology identified'}</h2>
          <p>Static repository evidence only. A successful runtime connection is never inferred.</p>
        </div>
        <span className="not-verified"><ShieldAlert size={14} />Connection not verified</span>
      </div>

      <div className="database-grid">
        <EvidenceGroup title="Database technologies" icon={Database} records={technologies} emptyText="No engine evidence found" />
        <EvidenceGroup title="ORMs & libraries" icon={Layers3} records={libraries} emptyText="No ORM evidence found" />
        <EvidenceGroup title="Drivers" icon={Package} records={drivers} emptyText="No driver evidence found" />
        <EvidenceGroup title="Migration tools" icon={GitBranch} records={migrations} emptyText="No migration tooling found" />
      </div>

      <article className="surface-card config-evidence-card">
        <SectionHeading
          eyebrow="VALUES NEVER EXPOSED"
          title="Configuration signals"
          action={<span className="count-badge">{configurations.length}</span>}
        />
        {configurations.length ? (
          <div className="configuration-list">
            {configurations.map((item, index) => (
              <div className="configuration-row" key={`${item.path}-${item.line}-${index}`}>
                <span className="config-redacted"><ShieldCheck size={15} />Redacted</span>
                <div><strong>{item.database || 'Database setting'}</strong><code>{item.key}</code></div>
                <code className="source-path">{item.path}{item.line ? `:${item.line}` : ''}</code>
                <ConfidenceBadge confidence={item.confidence} />
              </div>
            ))}
          </div>
        ) : (
          <EmptyState icon={ShieldCheck} title="No database configuration signals">
            Connection strings and secret values are not displayed here.
          </EmptyState>
        )}
      </article>

      <div className="privacy-note">
        <ShieldCheck size={16} />
        <span>Configuration values are redacted. Static analysis cannot verify credentials or live connectivity.</span>
      </div>
    </div>
  )
}

function Results({ analysis, activeTab, setActiveTab, stats }) {
  const repository = analysis.repository || {}

  return (
    <section className="results-section">
      <div className="repo-heading">
        <div className="repo-avatar"><GitBranch size={23} /></div>
        <div className="repo-title-block">
          <div className="repo-breadcrumb">
            <span>ANALYSIS REPORT</span>
            <span className="breadcrumb-dot">/</span>
            <span>{repository.default_branch || 'default branch'}</span>
          </div>
          <h2>{repository.full_name || repository.name || 'Repository'}</h2>
          <p>{repository.description || 'No repository description provided.'}</p>
        </div>
        {repository.url && (
          <a className="repo-external-link" href={repository.url} target="_blank" rel="noreferrer">
            View on GitHub <ExternalLink size={14} />
          </a>
        )}
      </div>

      <div className="repo-meta">
        <span><Star size={15} />{formatNumber(repository.stars)} stars</span>
        <span><GitFork size={15} />{formatNumber(repository.forks)} forks</span>
        {repository.license && <span><ShieldCheck size={15} />{repository.license}</span>}
        <span className="meta-analysis"><Clock3 size={14} />On-demand analysis</span>
      </div>

      <nav className="results-tabs" aria-label="Analysis sections" role="tablist">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            aria-selected={activeTab === id}
            className={`results-tab ${activeTab === id ? 'active' : ''}`}
            id={`tab-${id}`}
            key={id}
            onClick={() => setActiveTab(id)}
            role="tab"
            type="button"
          >
            <Icon size={16} />{label}
          </button>
        ))}
      </nav>

      <div aria-labelledby={`tab-${activeTab}`} className="results-panel" role="tabpanel">
        {activeTab === 'overview' && <OverviewTab analysis={analysis} stats={stats} />}
        {activeTab === 'architecture' && (
          <ArchitectureTab
            architecture={analysis.architecture || {}}
            pythonAnalysis={analysis.python_analysis}
          />
        )}
        {activeTab === 'dependencies' && <DependenciesTab dependencyAnalysis={analysis.dependency_analysis || {}} />}
        {activeTab === 'python' && <PythonTab pythonAnalysis={analysis.python_analysis || {}} />}
        {activeTab === 'database' && <DatabaseTab database={analysis.database_analysis || {}} />}
      </div>
    </section>
  )
}

function App() {
  const [repoUrl, setRepoUrl] = useState('')
  const [inputError, setInputError] = useState('')
  const [apiError, setApiError] = useState(null)
  const [analysis, setAnalysis] = useState(null)
  const [isLoading, setIsLoading] = useState(false)
  const [activeTab, setActiveTab] = useState('overview')
  const [apiStatus, setApiStatus] = useState('checking')

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${API_BASE_URL}/api/health`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('Health check failed')
        return response.json()
      })
      .then((payload) => {
        setApiStatus(payload?.status === 'healthy' ? 'online' : 'offline')
      })
      .catch(() => {
        if (!controller.signal.aborted) setApiStatus('offline')
      })
    return () => controller.abort()
  }, [])

  const stats = useMemo(() => {
    const files = Object.values(analysis?.python_analysis || {}).filter((file) => file?.success)
    const dependencies = analysis?.dependency_analysis || {}
    const optionalCount = Object.values(dependencies.optional || {})
      .reduce((sum, group) => sum + group.length, 0)
    return {
      functions: files.reduce((sum, file) => sum + (file.summary?.total_functions || 0), 0),
      classes: files.reduce((sum, file) => sum + (file.summary?.total_classes || 0), 0),
      dependencies:
        (dependencies.runtime?.length || 0) +
        (dependencies.development?.length || 0) +
        (dependencies.locked?.length || 0) +
        (dependencies.constraints?.length || 0) +
        optionalCount,
    }
  }, [analysis])

  const runAnalysis = async (event) => {
    event?.preventDefault()
    const validationError = validateRepositoryUrl(repoUrl)
    if (validationError) {
      setInputError(validationError)
      setApiError(null)
      return
    }

    setInputError('')
    setApiError(null)
    setAnalysis(null)
    setIsLoading(true)
    setActiveTab('overview')

    try {
      const response = await fetch(`${API_BASE_URL}/api/repositories/analyze/code`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_url: repoUrl.trim() }),
      })
      setApiStatus('online')
      const payload = await response.json().catch(() => null)
      if (!response.ok) {
        setApiError(getApiError(response, payload))
        return
      }
      if (!payload?.success || !payload?.repository) {
        setApiError({
          title: 'Unexpected analysis response',
          message: 'The backend did not return a repository analysis.',
        })
        return
      }
      setAnalysis(payload)
    } catch (error) {
      if (error instanceof TypeError) setApiStatus('offline')
      setApiError({
        title: 'Could not reach the analysis service',
        message: error instanceof TypeError
          ? 'Check that FastAPI is running on http://localhost:8000, then try again.'
          : 'An unexpected network error occurred. Please try again.',
      })
    } finally {
      setIsLoading(false)
    }
  }

  const chooseExample = (url) => {
    setRepoUrl(url)
    setInputError('')
    setApiError(null)
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a aria-label="Repolense home" className="brand" href="/">
          <span className="brand-mark"><Waypoints size={19} /></span>
          <span>Repolense</span>
        </a>
        <div className="topbar-right">
          <span className={`topbar-status status-${apiStatus}`}>
            <i />
            {apiStatus === 'online' ? 'API connected' : apiStatus === 'checking' ? 'Checking API' : 'API offline'}
          </span>
          <a className="github-link" href="https://github.com" target="_blank" rel="noreferrer" aria-label="GitHub">
            <GitBranch size={19} />
          </a>
        </div>
      </header>

      <main>
        <section className="hero-section">
          <div className="hero-copy">
            <span className="hero-kicker"><Sparkles size={14} /> CODEBASE INTELLIGENCE, SIMPLIFIED</span>
            <h1>See the shape of<br /><span>your code.</span></h1>
            <p>Turn a GitHub repository into a clear, navigable map of its architecture, dependencies and Python internals.</p>
          </div>

          <form className={`analyze-form ${inputError ? 'has-error' : ''}`} onSubmit={runAnalysis} noValidate>
            <label htmlFor="repository-url">PUBLIC GITHUB REPOSITORY</label>
            <div className="input-row">
              <span className="input-github"><GitBranch size={19} /></span>
              <input
                autoComplete="url"
                aria-describedby={inputError ? 'url-error' : 'url-hint'}
                aria-invalid={Boolean(inputError)}
                id="repository-url"
                onChange={(event) => {
                  setRepoUrl(event.target.value)
                  if (inputError) setInputError('')
                }}
                placeholder="https://github.com/owner/repository"
                spellCheck="false"
                type="url"
                value={repoUrl}
              />
              <button className="analyze-button" disabled={isLoading} type="submit">
                {isLoading ? <LoaderCircle className="button-spinner" size={17} /> : <Sparkles size={16} />}
                {isLoading ? 'Analyzing' : 'Analyze repo'}
                {!isLoading && <ArrowRight size={15} />}
              </button>
            </div>
            {inputError ? (
              <span className="input-error" id="url-error"><AlertCircle size={14} />{inputError}</span>
            ) : (
              <div className="form-foot" id="url-hint">
                <span><ShieldCheck size={13} /> Public repositories only</span>
                <span>No login · No history stored</span>
              </div>
            )}
          </form>

          <div className="examples">
            <span>Try an example</span>
            {EXAMPLE_REPOS.map((example) => (
              <button key={example.url} onClick={() => chooseExample(example.url)} type="button">
                {example.label}<ArrowDownRight size={12} />
              </button>
            ))}
          </div>
          <div className="hero-decoration decoration-a" />
          <div className="hero-decoration decoration-b" />
        </section>

        {apiError && <ErrorPanel error={apiError} onRetry={runAnalysis} />}
        {isLoading && <LoadingPanel repoName={repoUrl.split('/').filter(Boolean).pop()} />}
        {analysis ? (
          <Results
            activeTab={activeTab}
            analysis={analysis}
            setActiveTab={setActiveTab}
            stats={stats}
          />
        ) : !isLoading && !apiError ? (
          <WelcomePanel />
        ) : null}
      </main>

      <footer className="footer">
        <span><span className="footer-mark">◈</span> Repolense</span>
        <span>Static analysis, not runtime verification.</span>
        <span>Built for curious developers <span className="footer-heart">✦</span></span>
      </footer>
    </div>
  )
}

export default App
