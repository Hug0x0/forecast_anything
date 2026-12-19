import type { ReactNode } from 'react';
import { PLATE, drawPlate, xAt } from './plate';
import { DOMAINS, PROTOCOL_URL, REPO, RESULTS_URL } from './results';
import { CUT_COUNT, GRID, MONTHS, TOTAL, VITE, drawVite, vx } from './vitePlate';

const DOCS = `${REPO}/tree/main/docs`;
const PRIVACY = `${REPO}/blob/main/docs/privacy.md`;
const SERIES_URL = `${REPO}/blob/main/benchmarks/public-series-results.md`;
const ISSUES = `${REPO}/labels/good%20first%20issue`;
const RELEASES = `${REPO}/releases/latest`;
const WEIGHTS = 'https://huggingface.co/mistralai/Timestral-28M/blob/49b26409ac87b5935539a5d8ffe7f397b720db47/LICENSE';
const UV = 'https://docs.astral.sh/uv/getting-started/installation/';
const INSTALL = 'uv tool install --python 3.12 "forecast-anything[mcp]"';
const SETUP = 'forecast-anything setup --client claude-desktop --prepare-model';
const DEMO = 'forecast-anything demo';
const PLUGIN = '/plugin install forecast-anything --marketplace francescogabrieli/forecast_anything';

function Arrow({ direction = 'out' }: { direction?: 'out' | 'right' | 'down' }) {
  const d = { out: 'M4 12 12 4M6 4h6v6', right: 'M2 8h11M9 4l4 4-4 4', down: 'M8 2v11M4 9l4 4 4-4' }[direction];
  return (
    <svg className="arrow" viewBox="0 0 16 16" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function Rings() {
  const cx = 500;
  const cy = 520;
  return (
    <g className="construction" aria-hidden="true">
      {Array.from({ length: 11 }, (_, i) => (
        <circle key={i} cx={cx} cy={cy} r={(i + 1) * 50} className={i % 3 === 2 ? 'ring strong' : 'ring'} />
      ))}
      {Array.from({ length: 36 }, (_, i) => {
        const t = (i * Math.PI) / 18;
        return <line key={i} x1={cx} y1={cy} x2={cx + Math.cos(t) * 560} y2={cy + Math.sin(t) * 560} className="spoke" />;
      })}
      {[[cx, cy - 470], [cx + 455, cy + 120], [cx - 300, cy + 360], [cx + 330, cy - 330]].map(([x, y], i) => (
        <g key={i} className="register" transform={`translate(${x} ${y})`}>
          <circle r={9} />
          <path d="M-16 0H16M0-16V16" />
        </g>
      ))}
      <g className="grid-patch" transform="translate(830 820)">
        {Array.from({ length: 5 }, (_, i) => (
          <path key={i} d={`M0 ${i * 12}H48M${i * 12} 0V48`} />
        ))}
      </g>
      <text className="coords" x={870} y={210}>51.4778° N</text>
      <text className="coords" x={870} y={228}>0.0015° W</text>
    </g>
  );
}

function Ruler({ cutX }: { cutX: number }) {
  return (
    <g className="ruler" aria-hidden="true">
      <line x1={xAt(PLATE.minCut)} x2={xAt(PLATE.maxCut)} y1={800} y2={800} className="ruler-base" />
      {Array.from({ length: PLATE.maxCut - PLATE.minCut + 1 }, (_, i) => {
        const index = PLATE.minCut + i;
        return <line key={index} x1={xAt(index)} x2={xAt(index)} y1={800} y2={index % 5 ? 808 : 818} className="tick" />;
      })}
      <path className="cut-index" d={`M${cutX} 792l-7 -12h14z`} />
      <text className="plate-label ruler-label" x={xAt(PLATE.minCut)} y={842}>DRAG THE CUTOFF ALONG THE SCALE</text>
    </g>
  );
}

function PlateFigure() {
  const plate = drawPlate();
  return (
    <figure className="plate" id="plate" data-cut={plate.cut}>
      <svg viewBox="0 20 1000 940" preserveAspectRatio="xMinYMid slice" role="img" aria-labelledby="plate-title plate-desc">
        <title id="plate-title">Engraved plate of an illustrative forecast</title>
        <desc id="plate-desc">
          An observed daily series up to a cutoff, the values that arrived later as dots, a fan of possible futures sampled from what was known at the cutoff, and their median in red.
        </desc>
        <defs>
          <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" className="hatch-line" />
          </pattern>
        </defs>
        <Rings />
        <g className="futures">
          {plate.futures.map((d, i) => (
            <path key={i} d={d} className="future" />
          ))}
        </g>
        <g className="later">
          {plate.later.map(([x, y], i) => (
            <circle key={i} cx={x} cy={y} r={2.4} />
          ))}
        </g>
        <path d={plate.history} className="history" />
        <path d={plate.median} className="median" />
        <line className="cut-rule" x1={plate.cutX} x2={plate.cutX} y1={40} y2={792} />
        <circle className="cut-ring" cx={plate.cutX} cy={plate.cutY} r={26} />
        <circle className="cut-dot" cx={plate.cutX} cy={plate.cutY} r={11} />
        <text className="plate-label cut-label" x={plate.cutX + 14} y={168}>
          CUTOFF<tspan className="long"> · KNOWN UNTIL HERE</tspan>
        </text>
        <text className="plate-label observed-label" x={plate.cutX - 200} y={420}>OBSERVED</text>
        <text className="plate-label" x={640} y={300}>POSSIBLE FUTURES</text>
        <Ruler cutX={plate.cutX} />
      </svg>
      <label className="cut-control" hidden>
        <span className="visually-hidden">Cutoff position</span>
        <input type="range" min={PLATE.minCut} max={PLATE.maxCut} defaultValue={PLATE.defaultCut} step={1} />
      </label>
      <figcaption>
        <span>Fig. 1.</span> An illustrative series. Dots are the values that arrived after the cutoff.
      </figcaption>
    </figure>
  );
}

function VitePlateFigure() {
  const plate = drawVite();
  const axis = VITE.bottom + 24;
  return (
    <figure className="vite" id="vite-plate" data-cut={plate.cut}>
      <p className="readout" aria-live="polite">
        Cutoff <data className="cut-date" value={plate.cutDay}>{plate.cutDay}</data>
        <span className="tally">
          <data className="inside">{plate.inside}</data> of <data className="scored">{plate.scored}</data> later days inside the band
        </span>
        <span className="total">
          All {CUT_COUNT} cutoffs: <data value={TOTAL.inside}>{TOTAL.inside.toLocaleString('en')}</data> of <data value={TOTAL.scored}>{TOTAL.scored.toLocaleString('en')}</data>, {Math.round((100 * TOTAL.inside) / TOTAL.scored)}%
        </span>
      </p>
      <svg viewBox={`0 0 ${VITE.width} ${VITE.height}`} role="img" aria-labelledby="vite-title vite-desc">
        <title id="vite-title">Daily npm downloads of vite with a Timestral 28M forecast from one cutoff</title>
        <desc id="vite-desc">
          The downloads published by the cutoff as a black line, the values that arrived later as blue dots, and the forecast issued from the cutoff: its 10 to 90% band hatched, its other quantiles as fine lines and its median in red.
        </desc>
        <defs>
          <pattern id="vite-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" className="hatch-line" />
          </pattern>
          <clipPath id="vite-clip">
            <rect x={vx(0)} y={VITE.top - 20} width={vx(VITE.days) - vx(0)} height={VITE.bottom - VITE.top + 40} />
          </clipPath>
        </defs>
        <g className="grid" aria-hidden="true">
          {GRID.map(({ y, label }) => (
            <g key={label}>
              <line x1={vx(0)} x2={vx(VITE.days - 1)} y1={y} y2={y} />
              <text x={vx(0) - 14} y={y + 5} textAnchor="end" className="axis-label">{label}</text>
            </g>
          ))}
          <line x1={vx(0)} x2={vx(VITE.days - 1)} y1={axis} y2={axis} className="ruler-base" />
          {MONTHS.map(({ x, label }) => (
            <g key={label}>
              <line x1={x} x2={x} y1={axis} y2={axis + 12} className="tick" />
              <text x={x + 6} y={axis + 30} className="axis-label">{label}</text>
            </g>
          ))}
          {Array.from({ length: VITE.maxCut - VITE.minCut + 1 }, (_, i) => (
            <line key={i} x1={vx(VITE.minCut + i)} x2={vx(VITE.minCut + i)} y1={axis} y2={axis + 5} className="tick" />
          ))}
        </g>
        <g className="futures" clipPath="url(#vite-clip)">
          <path d={plate.band} className="band" />
          {plate.futures.map((d, i) => (
            <path key={i} d={d} className="future" />
          ))}
        </g>
        <g className="later">
          {plate.later.map(([x, y], i) => (
            <circle key={i} cx={x} cy={y} r={3} />
          ))}
        </g>
        <path d={plate.gaps} className="gap" />
        <path d={plate.history} className="history" />
        <path d={plate.median} className="median" />
        <line className="cut-rule" x1={plate.cutX} x2={plate.cutX} y1={VITE.top - 20} y2={axis} />
        <path className="cut-index" d={`M${plate.cutX} ${axis - 4}l-7 -12h14z`} />
        <circle className="cut-dot" cx={plate.cutX} cy={plate.cutY} r={7} />
      </svg>
      <label className="cut-control" hidden>
        <span className="visually-hidden">Cutoff date</span>
        <input type="range" min={0} max={CUT_COUNT - 1} defaultValue={CUT_COUNT - 1} step={1} aria-valuetext={plate.cutDay} />
      </label>
      <figcaption>
        <span>Fig. 3.</span> Daily {VITE.label}. Each forecast runs {VITE.horizon} days from what npm had published at the cutoff, and a day counts as published {VITE.delayDays} days after it starts. The hatched band runs from the 10th to the 90th percentile, so it should hold about 80% of what happens; dots are what did. npm reported no downloads for any package on 14, 19 and 20 October; the dashed line bridges those days and they are not scored.
      </figcaption>
    </figure>
  );
}

function Command({ text, label, prompt = true }: { text: string; label: string; prompt?: boolean }) {
  return (
    <div className="command" role="group" aria-label={label}>
      <code>
        {prompt ? <span aria-hidden="true">$ </span> : null}
        {text}
      </code>
      <button type="button" className="copy" data-copy={text} hidden>
        Copy
      </button>
    </div>
  );
}

function Section({ id, title, children, lede }: { id: string; title: ReactNode; lede?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} className="section" aria-labelledby={`${id}-title`}>
      <div className="rule" aria-hidden="true" />
      <h2 id={`${id}-title`}>{title}</h2>
      {lede ? <p className="lede">{lede}</p> : null}
      {children}
    </section>
  );
}

function KnownFigure() {
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
  return (
    <figure className="known">
      <svg viewBox="0 0 744 200" role="img" aria-labelledby="known-title">
        <title id="known-title">Each day's sales total becomes known at 20:00; a forecast issued on Thursday at noon sees Monday to Wednesday only.</title>
        <defs>
          <pattern id="known-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="5" className="hatch-line" />
          </pattern>
        </defs>
        <line x1="20" y1="120" x2="700" y2="120" className="axis" />
        {days.map((day, i) => {
          const x = 40 + i * 140;
          const known = i < 3;
          return (
            <g key={day}>
              <rect x={x} y={70} width={120} height={50} className={known ? 'day known-day' : 'day'} />
              {known ? <rect x={x} y={70} width={120} height={50} fill="url(#known-hatch)" /> : null}
              <text x={x + 8} y={100} className="day-label">{day}</text>
              <line x1={x + 100} y1={120} x2={x + 100} y2={150} className="publish" />
              <text x={x + 100} y={170} className="publish-label">20:00</text>
            </g>
          );
        })}
        <line x1="520" y1="30" x2="520" y2="190" className="issue" />
        <text x="512" y="44" className="issue-label" textAnchor="end">FORECAST ISSUED THU 12:00</text>
      </svg>
      <figcaption>
        <span>Fig. 2.</span> A daily total known at closing time. On Thursday at noon, Thursday is not yet known, so the forecast cannot use it.
      </figcaption>
    </figure>
  );
}

function Results() {
  return (
    <div className="results">
      <table>
        <caption>
          <span>Table 1.</span> Final holdout, evaluated once. For Timestral 123M, the error column is relative to seasonal naive: lower is better, and 1.00 means as good as repeating the last season. The coverage column is its 80% interval.
        </caption>
        <thead>
          <tr>
            <th scope="col">Domain</th>
            <th scope="col">Error against seasonal naive</th>
            <th scope="col">Automatic choice against best Timestral</th>
            <th scope="col">80% interval coverage</th>
          </tr>
        </thead>
        <tbody>
          {DOMAINS.map(domain => (
            <tr key={domain.name}>
              <th scope="row">
                {domain.name}
                <small>
                  {domain.data} · {domain.horizon} · {domain.windows}
                </small>
              </th>
              <td>
                <span className="bar" style={{ '--value': domain.relativeMase } as React.CSSProperties} aria-hidden="true">
                  <span />
                </span>
                <data value={domain.relativeMase}>{domain.relativeMase.toFixed(2)}</data>
              </td>
              <td>
                <data value={domain.choiceRatio}>{domain.choiceRatio.toFixed(3)}</data>
              </td>
              <td>
                <data value={domain.coverage80}>{Math.round(domain.coverage80 * 100)}%</data>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        The automatic choice was fixed on development data before the holdout was opened, and had to stay within 1% of the best single Timestral checkpoint in every domain. It did. On M4 daily, ETS, Theta and AutoARIMA came within 2.5% of Timestral 123M. These numbers describe these frozen origins only.{' '}
        <a href={RESULTS_URL}>
          Full results <Arrow />
        </a>{' '}
        <a href={PROTOCOL_URL}>
          Protocol <Arrow />
        </a>
      </p>
    </div>
  );
}

export function App() {
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="masthead">
        <a className="brand" href="#top">
          <svg className="brand-mark" viewBox="24 24 208 208" aria-hidden="true">
            <path d="M128 24A104 104 0 0 0 128 232Z" fill="var(--ink)" />
            <path d="M140 34H172.5V62H140ZM140 74H216.9V102H140ZM140 154H216.9V182H140ZM140 194H172.5V222H140Z" fill="var(--ink)" />
            <path d="M140 114H231.1V142H140Z" fill="var(--red)" />
          </svg>
          Forecast Anything
        </a>
        <nav aria-label="Primary">
          <a href="#how">How it works</a>
          <a href="#results">Results</a>
          <a href="#start">Install</a>
          <a href={REPO}>
            GitHub <Arrow />
          </a>
        </nav>
      </header>
      <main id="main">
        <section className="hero" id="top" aria-labelledby="hero-title">
          <div className="hero-copy">
            <h1 id="hero-title">
              <span>See what</span> <span>comes next.</span> <span>Check it later.</span>
            </h1>
            <p className="hero-lede">
              Forecast Anything runs a forecasting model on your own machine and gives it to Claude, Codex or any MCP client. Every forecast keeps a record you can check later. A new workspace uses Amazon's Chronos-3 Small; Google's TimesFM and Mistral's Timestral are also available.
            </p>
            <div className="actions">
              <a className="button" href={REPO}>
                Star on GitHub <Arrow direction="right" />
              </a>
              <a className="quiet-link" href="#start">
                Install <Arrow direction="down" />
              </a>
            </div>
          </div>
          <PlateFigure />
        </section>

        <Section
          id="rule"
          title="A forecast only sees what was known."
          lede="Every observation carries two times: when it happened, and when it became available. Forecast Anything refuses anything that was not available at the cutoff, so a backtest cannot quietly use tomorrow's numbers."
        >
          <KnownFigure />
        </Section>

        <Section
          id="check"
          title="Now on a series you know."
          lede="Drag the cutoff. The forecast redraws from the days npm had published by then, and the dots show what came next."
        >
          <VitePlateFigure />
          <p className="aside">
            <span>Fig. 3:</span> one of 12 out of 25 pre-registered series passed. Before running anything we fixed the 25 public series (npm, PyPI and Wikipedia) and the pass mark: a lower week-ahead error than a weekly seasonal baseline in all three backtest periods, and 80% intervals that caught between 70 and 90% of outcomes. vite is one of the 12; react is one of the 13 that failed.{' '}
            <a href={SERIES_URL}>
              All 25 results <Arrow />
            </a>
          </p>
        </Section>

        <Section id="how" title="Ask in plain language. The core does the arithmetic.">
          <ol className="steps">
            <li>
              <h3>Point it at a CSV or Excel file.</h3>
              <p>
                Your assistant previews the file from a folder you approved and asks only what it cannot infer: when each value becomes known, its unit, its cadence. You confirm, and the data is frozen as a snapshot.
              </p>
            </li>
            <li>
              <h3>Ask for a forecast.</h3>
              <p>
                The model runs locally on CPU, with no API key. The answer carries point forecasts, an uncertainty band, the model revision and a seasonal baseline to compare against.
              </p>
            </li>
            <li>
              <h3>Hold it to account.</h3>
              <p>
                Replay past cutoffs as a backtest, or score the forecast later against the values that arrived. Every run is stored immutably, so the record cannot be rewritten after the fact.
              </p>
            </li>
          </ol>
          <p className="aside">
            The assistant assembles requests; the local core validates them and computes every number. Its prose is never used as evidence.
          </p>
        </Section>

        <Section
          id="results"
          title="Measured once, on a holdout we did not tune on."
          lede="Before opening a reserved holdout of four public datasets, we wrote down the question and the pass mark. Then we ran it once and published what came out."
        >
          <Results />
        </Section>

        <Section
          id="start"
          title="Install it, or try it in a terminal."
          lede="Install the command once. Then connect the assistant you use, or run the demo without one."
        >
          <div className="start">
            <ol className="install">
              <li>
                <h3 className="route-title">Install the command</h3>
                <Command text={INSTALL} label="Install command" />
                <p>
                  Installs <code>forecast-anything</code> from PyPI. You need git and{' '}
                  <a href={UV}>
                    uv <Arrow />
                  </a>{' '}
                  first. Every route below starts here.
                </p>
              </li>
              <li>
                <h3 className="route-title">Connect your assistant</h3>
                <Command text={SETUP} label="Setup command" />
                <p>
                  Prepares the default model, runs the workspace as a login service on macOS or Linux, and registers it with Claude Desktop. Use <code>--client claude-code</code> or <code>codex</code> for those clients, or <code>none</code> for any other MCP client, which prints a config snippet instead.
                </p>
              </li>
              <li>
                <h3 className="route-title">Or try it in a terminal</h3>
                <Command text={DEMO} label="Demo command" />
                <p>
                  Without the setup above, run <code>forecast-anything model prepare chronos_3_small</code> once first. No assistant and no account: the demo forecasts the daily npm downloads of vite on your machine. <code>forecast-anything demo npm &lt;package&gt;</code> does the same for any npm package.
                </p>
              </li>
            </ol>
            <div className="then">
              <p className="then-title">Then ask</p>
              <blockquote>“Forecast the next two weeks of sales.csv and tell me how much to trust it.”</blockquote>
              <p>
                <a href={`${DOCS}/quickstart.md`}>
                  Quickstart <Arrow />
                </a>{' '}
                <a href={`${DOCS}/installation.md`}>
                  Installation guide <Arrow />
                </a>
              </p>
            </div>
          </div>
          <div className="routes">
            <div>
              <h3 className="route-title">Claude Desktop extension</h3>
              <p>
                macOS only. After the install command and <code>setup --client none --prepare-model</code>, open the <code>.mcpb</code> file from the{' '}
                <a href={RELEASES}>
                  latest release <Arrow />
                </a>
                . Remove any <code>claude-desktop</code> entry first, or two servers run.
              </p>
            </div>
            <div>
              <h3 className="route-title">Claude Code plugin</h3>
              <p>
                After the install command and <code>setup --client none --prepare-model</code>, run this in Claude Code 2.1.275 or later. Do not also run <code>setup --client claude-code</code>.
              </p>
              <Command text={PLUGIN} label="Plugin command" prompt={false} />
            </div>
          </div>
        </Section>

        <section className="close" aria-labelledby="close-title">
          <h2 id="close-title">Forecast anything. Check everything.</h2>
          <p>
            Open source under Apache 2.0. Parquet, Google Sheets, Cursor and VS Code support are waiting as{' '}
            <a href={ISSUES}>good first issues</a>.
          </p>
          <a className="button" href={REPO}>
            Star on GitHub <Arrow direction="right" />
          </a>
        </section>
      </main>
      <footer className="colophon">
        <p>
          Forecast Anything is independent and not affiliated with Amazon, Google, Mistral AI or Anthropic. Code under the <a href="LICENSE.txt">Apache License 2.0</a>. Each model's weights are licensed by its vendor. Timestral's are under a <a href={WEIGHTS}>modified MIT license</a> from Mistral AI. Fonts under the <a href="font-license.txt">SIL Open Font License</a>.
        </p>
        <nav aria-label="Footer">
          <a href={DOCS}>Documentation</a>
          <a href={RESULTS_URL}>Results</a>
          <a href={PRIVACY}>Privacy</a>
          <a href={REPO}>GitHub</a>
        </nav>
      </footer>
    </>
  );
}
