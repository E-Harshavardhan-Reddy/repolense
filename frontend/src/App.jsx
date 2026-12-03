import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { LoaderCircle } from 'lucide-react'
import './App.css'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
const ArchitectureGraph = lazy(() => import('./ArchitectureGraph.jsx'))

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'source', label: 'Source files' },
  { id: 'architecture', label: 'Architecture' },
  { id: 'dependencies', label: 'Dependencies' },
  { id: 'python', label: 'Python files' },
  { id: 'database', label: 'Database' },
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

function EmptyState({ title, children }) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}

function SectionHeading({ title, action }) {
  return (
    <div className="section-heading">
      <div>
        <h2>{title}</h2>
      </div>
      {action}
    </div>
  )
}

function StatCard({ label, value, detail }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd><strong>{value}</strong>{detail && <span>{detail}</span>}</dd>
    </div>
  )
}

function PathText({ path }) {
  const i = path.lastIndexOf('/')
  return (
    <span className="path" title={path}>
      {i >= 0 && <span className="path-dir">{path.slice(0, i + 1)}</span>}
      <span className="path-file">{path.slice(i + 1)}</span>
    </span>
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
    <section className="intro">
      <h2>What the report contains</h2>
      <ul>
        <li>Source files and language breakdowns across many ecosystems</li>
        <li>Declared dependencies from common language manifests</li>
        <li>Internal module connections and entry-point candidates for detected languages</li>
        <li>Python functions, classes, routes and imports</li>
        <li>Database libraries and config keys, with values redacted</li>
      </ul>
      <p className="muted-note">Analysis is static. Nothing is stored and no GitHub login is needed.</p>
    </section>
  )
}

function LoadingPanel({ repoName }) {
  return (
    <section className="status-block" role="status">
      <LoaderCircle className="spin" size={16} aria-hidden="true" />
      <div>
        <strong>Analyzing {repoName || 'repository'}…</strong>
        <p>Reading source files and manifests, building the module graph, and parsing Python details. Large repositories take longer.</p>
      </div>
    </section>
  )
}

function ErrorPanel({ error, onRetry }) {
  return (
    <section className="error-panel" role="alert">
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
      <SectionHeading title="Languages" />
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
        <EmptyState title="No language data available">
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
      <EmptyState title="No entry points detected">
        Static filename and language-aware heuristics did not identify a likely start file.
      </EmptyState>
    )
  }

  return (
    <div className="entry-list">
      {visible.map((entry) => (
        <div className="entry-row" key={entry.path}>
          <div className="entry-copy">
            <code>{entry.path}</code>
            <span>{entry.evidence?.join(' · ') || 'Candidate entry point'}</span>
          </div>
          {entry.language && <span className="scope-pill">{entry.language}</span>}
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
  const sourceSummary = analysis.source_analysis?.summary || {}

  return (
    <div className="tab-content">
      <dl className="stats">
        <StatCard label="Source files" value={formatNumber(sourceSummary.files_discovered)} detail="recognized by extension" />
        <StatCard label="Languages" value={formatNumber(sourceSummary.languages_detected?.length)} detail="in source inventory" />
        <StatCard label="Python functions" value={formatNumber(stats.functions)} detail={`${formatNumber(stats.classes)} classes`} />
        <StatCard label="Dependencies" value={formatNumber(stats.dependencies)} detail="across all groups" />
      </dl>

      {analysis.analysis_completeness?.is_partial && (
        <div className="partial-banner" role="status">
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
            title="Entry points"
            action={<span className="count-badge">{architecture.entry_points?.length || 0}</span>}
          />
          <EntryPointList entryPoints={architecture.entry_points || []} compact />
        </article>
      </div>

      <div className="summary-strip">
        <div><span>Files in tree</span><strong>{formatNumber(summary.files_discovered)}</strong></div>
        <div><span>Python parsed</span><strong>{formatNumber(analysis.files_analyzed)}</strong></div>
        <div><span>Source languages</span><strong>{formatNumber(sourceSummary.languages_detected?.length)}</strong></div>
        <div><span>Configurations</span><strong>{formatNumber(summary.important_files_discovered)}</strong></div>
        <div><span>Default branch</span><strong className="branch-value">{analysis.repository?.default_branch || '—'}</strong></div>
      </div>
    </div>
  )
}

function ArchitectureTab({ architecture }) {
  const edges = architecture.internal_imports || []

  return (
    <div className="tab-content">
      <div className="section-lede">
        <h2>How repository modules connect</h2>
        <p>Language-aware static analysis. Only internal import or path references resolving to repository files are shown. {formatNumber(edges.length)} relationships found.</p>
      </div>

      <article className="surface-card">
        <SectionHeading
          title="Entry points"
          action={<span className="count-badge">{architecture.entry_points?.length || 0}</span>}
        />
        <EntryPointList entryPoints={architecture.entry_points || []} />
      </article>

      <Suspense fallback={<div className="architecture-flow-loading">Loading interactive graph...</div>}>
        <ArchitectureGraph
          architecture={architecture}
        />
      </Suspense>

      <article className="surface-card import-card">
        <SectionHeading
          title="Module relationships"
          action={<span className="count-badge">{edges.length}</span>}
        />
        {edges.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr><th>Language</th><th>Source file</th><th>Target file</th><th>Reference</th><th className="num">Line</th></tr>
              </thead>
              <tbody>
                {edges.map((edge, index) => (
                  <tr key={`${edge.source}-${edge.line}-${index}`}>
                    <td>{edge.language || 'Python'}</td>
                    <td><PathText path={edge.source} /></td>
                    <td><PathText path={edge.target} /></td>
                    <td><code>{edge.import}</code></td>
                    <td className="num">{edge.line}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No internal module references found">
            External packages and ambiguous module matches are intentionally excluded.
          </EmptyState>
        )}
      </article>
    </div>
  )
}

function SourceFilesTab({ sourceAnalysis = {} }) {
  const [query, setQuery] = useState('')
  const files = sourceAnalysis.files || []
  const summary = sourceAnalysis.summary || {}
  const filteredFiles = files.filter((file) => (
    `${file.path} ${file.language}`.toLowerCase().includes(query.toLowerCase())
  ))

  return (
    <div className="tab-content">
      <div className="section-lede">
        <h2>Source file inventory</h2>
        <p>
          {formatNumber(summary.files_discovered)} files recognized across{' '}
          {formatNumber(summary.languages_detected?.length)} languages. This is
          a language-neutral file inventory, not a syntax or call-graph parser
          for every language.
        </p>
      </div>
      {summary.is_truncated && (
        <div className="notice-banner" role="status">
          Showing the first {formatNumber(summary.files_returned)} files.
        </div>
      )}
      <article className="surface-card dependency-table-card">
        <div className="table-toolbar">
          <div className="table-title"><strong>Files</strong><span>{formatNumber(filteredFiles.length)}</span></div>
          <label className="search-field">
            <input
              aria-label="Search source files"
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search files or languages"
              value={query}
            />
          </label>
        </div>
        {filteredFiles.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr><th>Path</th><th>Language</th><th className="num">Size</th></tr>
              </thead>
              <tbody>
                {filteredFiles.map((file) => (
                  <tr key={file.path}>
                    <td><PathText path={file.path} /></td>
                    <td>{file.language}</td>
                    <td className="num">{formatNumber(file.size_bytes)} bytes</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title={query ? 'No matching source files' : 'No supported source files found'}>
            {query ? 'Try another path or language.' : 'No files with recognized source extensions were found.'}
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
      <div className="section-lede">
        <h2>Dependency inventory</h2>
        <p>{formatNumber(rows.length)} declarations, kept separate by source file and environment group.</p>
      </div>

      {errors.length > 0 && (
        <div className="notice-banner" role="status">
          <span>{errors.length} dependency file{errors.length === 1 ? '' : 's'} could not be parsed.</span>
        </div>
      )}

      <article className="surface-card dependency-table-card">
        <div className="table-toolbar">
          <div className="table-title"><strong>Packages</strong><span>{filteredRows.length}</span></div>
          <label className="search-field">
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
          <EmptyState title={query ? 'No matching packages' : 'No dependencies found'}>
            {query ? 'Try another package name or source path.' : 'No supported dependency declarations were found in the repository.'}
          </EmptyState>
        )}
      </article>

      {errors.length > 0 && (
        <article className="surface-card parse-errors">
          <SectionHeading title="Configuration issues" />
          {errors.map((error, index) => (
            <div className="issue-row" key={`${error.path}-${index}`}>
              <code>{error.path}</code>
              <span>{error.error}</span>
            </div>
          ))}
        </article>
      )}
    </div>
  )
}

function FileAnalysisCard({ title, children }) {
  return (
    <section className="file-analysis-card">
      <h3>{title}</h3>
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
          <div><h2>Python files</h2></div>
          <span className="count-badge">{paths.length}</span>
        </div>
        <label className="search-field file-search">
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
              aria-current={path === activePath ? 'true' : undefined}
              className={`file-list-item ${path === activePath ? 'selected' : ''}`}
              key={path}
              onClick={() => setSelectedPath(path)}
              type="button"
            >
              <PathText path={path} />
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
                <h2><PathText path={activePath} /></h2>
              </div>
              {file.success ? <span className="parsed-pill">Parsed</span> : <span className="failed-pill">Syntax issue</span>}
            </div>
            {file.success ? (
              <>
                <div className="file-metrics">
                  <span>{file.summary?.total_functions || 0} functions</span>
                  <span>{file.summary?.total_classes || 0} classes</span>
                  <span>{file.summary?.total_imports || 0} imports</span>
                  <span>{file.summary?.total_api_routes || 0} routes</span>
                </div>
                <div className="file-analysis-grid">
                  <FileAnalysisCard title="Functions">
                    {file.functions?.length ? file.functions.map((fn, index) => (
                      <div className="symbol-row" key={`${fn.name}-${fn.line}-${index}`}>
                        <div><code>{fn.name}({fn.arguments?.join(', ') || ''})</code>{fn.class_name && <span className="symbol-owner">{fn.class_name}</span>}</div>
                        <span className="line-number">L{fn.line}</span>
                      </div>
                    )) : <p className="small-empty">No functions detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="Classes">
                    {file.classes?.length ? file.classes.map((cls, index) => (
                      <div className="symbol-row" key={`${cls.name}-${cls.line}-${index}`}>
                        <div><code>{cls.name}</code><span className="symbol-owner">{cls.methods?.length || 0} methods</span></div>
                        <span className="line-number">L{cls.line}</span>
                      </div>
                    )) : <p className="small-empty">No classes detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="API routes">
                    {file.api_routes?.length ? file.api_routes.map((route, index) => (
                      <div className="symbol-row" key={`${route.method}-${route.path}-${index}`}>
                        <div><span className={`method-pill method-${route.method.toLowerCase()}`}>{route.method}</span><code>{route.path}</code></div>
                        <span className="line-number">L{route.line}</span>
                      </div>
                    )) : <p className="small-empty">No API routes detected.</p>}
                  </FileAnalysisCard>
                  <FileAnalysisCard title="Imports">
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
              <div className="syntax-warning" role="alert">
                <div><strong>Could not parse this file</strong><p>{file.error}</p></div>
                {file.error_line && <span className="line-number">L{file.error_line}</span>}
              </div>
            )}
          </>
        ) : (
          <EmptyState title={paths.length ? 'No matching files' : 'No Python files analyzed'}>
            {paths.length ? 'Change your search to see source files.' : 'The repository did not contain Python source files in the analysis set.'}
          </EmptyState>
        )}
      </div>
    </div>
  )
}

function EvidenceGroup({ title, records, emptyText }) {
  return (
    <article className="surface-card evidence-card">
      <SectionHeading
        title={title}
        action={<span className="count-badge">{records.length}</span>}
      />
      {records.length ? (
        <div className="evidence-list">
          {records.map((record, index) => (
            <div className="evidence-row" key={`${record.name}-${index}`}>
              <div className="evidence-copy">
                <strong>{record.name}</strong>
                <span>{record.evidence?.map((evidence) => evidence.source_path).filter(Boolean).join(', ') || 'Source evidence'}</span>
              </div>
              <ConfidenceBadge confidence={record.confidence} />
            </div>
          ))}
        </div>
      ) : (
        <EmptyState title={emptyText} />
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
      <div className="section-lede">
        <h2>{technologies.length ? `${technologies.length} database ${technologies.length === 1 ? 'technology' : 'technologies'} identified` : 'No database technology identified'}</h2>
        <p>Static repository evidence only. A successful runtime connection is never inferred.</p>
        <p className="not-verified">Connection not verified</p>
      </div>

      <div className="database-grid">
        <EvidenceGroup title="Database technologies" records={technologies} emptyText="No engine evidence found" />
        <EvidenceGroup title="ORMs & libraries" records={libraries} emptyText="No ORM evidence found" />
        <EvidenceGroup title="Drivers" records={drivers} emptyText="No driver evidence found" />
        <EvidenceGroup title="Migration tools" records={migrations} emptyText="No migration tooling found" />
      </div>

      <article className="surface-card config-evidence-card">
        <SectionHeading
          title="Configuration signals"
          action={<span className="count-badge">{configurations.length}</span>}
        />
        {configurations.length ? (
          <div className="configuration-list">
            {configurations.map((item, index) => (
              <div className="configuration-row" key={`${item.path}-${item.line}-${index}`}>
                <span className="config-redacted">Redacted</span>
                <div><strong>{item.database || 'Database setting'}</strong><code>{item.key}</code></div>
                <code className="source-path">{item.path}{item.line ? `:${item.line}` : ''}</code>
                <ConfidenceBadge confidence={item.confidence} />
              </div>
            ))}
          </div>
        ) : (
          <EmptyState title="No database configuration signals">
            Connection strings and secret values are not displayed here.
          </EmptyState>
        )}
      </article>

      <div className="privacy-note">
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
        <div className="repo-title-block">
          <h2>{repository.full_name || repository.name || 'Repository'}</h2>
          <p>{repository.description || 'No repository description provided.'}</p>
        </div>
        {repository.url && (
          <a className="repo-external-link" href={repository.url} target="_blank" rel="noreferrer">
            View on GitHub<span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        )}
      </div>

      <dl className="repo-meta">
        <div><dt>Stars</dt><dd>{formatNumber(repository.stars)}</dd></div>
        <div><dt>Forks</dt><dd>{formatNumber(repository.forks)}</dd></div>
        {repository.license && <div><dt>License</dt><dd>{repository.license}</dd></div>}
      </dl>

      <nav className="results-tabs" aria-label="Analysis sections" role="tablist">
        {TABS.map(({ id, label }) => (
          <button
            aria-selected={activeTab === id}
            className={`results-tab ${activeTab === id ? 'active' : ''}`}
            id={`tab-${id}`}
            key={id}
            onClick={() => setActiveTab(id)}
            role="tab"
            type="button"
          >
            {label}
          </button>
        ))}
      </nav>

      <div aria-labelledby={`tab-${activeTab}`} className="results-panel" role="tabpanel">
        {activeTab === 'overview' && <OverviewTab analysis={analysis} stats={stats} />}
        {activeTab === 'source' && <SourceFilesTab sourceAnalysis={analysis.source_analysis || {}} />}
        {activeTab === 'architecture' && (
          <ArchitectureTab
            architecture={analysis.architecture || {}}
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
          ? 'Check that the API service is available and its CORS settings allow this website, then try again.'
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
          <img alt="Repolense" src="/repo-lens-logo.png" />
        </a>
        <span className={`topbar-status status-${apiStatus}`} role="status">
          <i aria-hidden="true" />
          {apiStatus === 'online' ? 'API connected' : apiStatus === 'checking' ? 'Checking API' : 'API offline'}
        </span>
      </header>

      <main>
        <section className="query">
          <h1>Analyze a code repository</h1>
          <form className={`analyze-form ${inputError ? 'has-error' : ''}`} onSubmit={runAnalysis} noValidate>
            <label htmlFor="repository-url">Public GitHub repository URL</label>
            <div className="input-row">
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
                {isLoading ? 'Analyzing…' : 'Analyze'}
              </button>
            </div>
            {inputError ? (
              <span className="input-error" id="url-error" role="alert">{inputError}</span>
            ) : (
              <span className="form-foot" id="url-hint">Public repositories only. Nothing is stored.</span>
            )}
          </form>
          <div className="examples">
            <span>Examples:</span>
            {EXAMPLE_REPOS.map((example) => (
              <button key={example.url} onClick={() => chooseExample(example.url)} type="button">
                {example.label}
              </button>
            ))}
          </div>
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

      <footer className="footer">Static analysis, not runtime verification.</footer>
    </div>
  )
}

export default App
