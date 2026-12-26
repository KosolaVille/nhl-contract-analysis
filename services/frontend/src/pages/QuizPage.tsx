import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { getJson, isMissing, useApi, type Quiz, type QuizDeal } from "../api";
import { Avatar } from "../components/RowCells";
import { Empty, Status } from "../components/Status";
import { money, moneyShort, positionName, season, toi } from "../format";
import { day as dayName } from "../paidOff";
import { addGuess, ageAt, dayBefore, HIGHEST, LOWEST, modelGuess, offBy, parseSaved, resume, score, shareText, START, STEP, tally, verdict, winner, type Round, type Saved } from "../quiz";

const STORE = "fairpuck.quiz";
function load(): Saved {
  try {
    return parseSaved(localStorage.getItem(STORE));
  } catch {
    return {}; // storage switched off: the game works, it just forgets
  }
}
function save(all: Saved) {
  try {
    localStorage.setItem(STORE, JSON.stringify(all));
  } catch {
    // as above
  }
}

/** Beat the model: guess five real contracts a day against the model (Ville 2026-12-26). */
export function QuizPage() {
  const [params] = useSearchParams();
  const asked = params.get("day") ?? undefined;
  const data = useApi(`quiz:${asked ?? "today"}`, () => getJson<Quiz>("/quiz", { day: asked }));
  const q = data.data;
  const ready = q && !data.loading ? q : null;
  const noSuchDay = asked !== undefined && !data.loading && isMissing(data.error);
  return (
    <>
      <header className="page-head">
        <p className="eyebrow">{ready ? `Game ${ready.number} · ${dayName(ready.day)}` : "Five contracts a day"}</p>
        <h1>Beat the model</h1>
        <p className="muted">
          Five real contracts, no names. Guess the yearly cap hit from what was known when he signed. The closer guess wins,
          yours or our model's.
        </p>
      </header>
      {!ready && <section className="card">{noSuchDay
        ? <Empty title="There is no game for this day"><Link to="/quiz">Play today's game</Link></Empty>
        : <Status loading={data.loading} error={data.error} lines={8} />}</section>}
      {ready && (ready.deals.length === 0
        ? <section className="card"><Empty title="No contracts today">The game needs the results of the model's own test. Try again tomorrow.</Empty></section>
        : <Game key={ready.day} fresh={ready} />)}
      <section className="card prose notes">
        <h2>How it works</h2>
        <ul>
          <li><strong>Real deals.</strong> All were signed since July 2024 for at least $2M a year. Everyone gets the same five, and new ones come every day.</li>
          <li><strong>The model plays fair.</strong> Its guess was made only from deals signed in earlier months, and it knows the length of the deal, as you do. It does look at more numbers than the table here.</li>
          <li><strong>The statistics</strong> are from his last two full seasons before signing. If he signed during a season, that season is not shown, because the totals would include games he played afterwards.</li>
          <li><strong>What is left out.</strong> Goalies, entry-level deals, deals with performance bonuses, and players with fewer than 20 NHL games in the last season shown.</li>
          <li><strong>Your results stay with you.</strong> They are saved in this browser only. We never see them.</li>
        </ul>
        <p className="source"><Link to="/accuracy">How close the model gets</Link> · <Link to="/methodology">How it works</Link></p>
      </section>
    </>
  );
}

function Game({ fresh }: { fresh: Quiz }) {
  const [saved, setSaved] = useState<Saved>(load);
  // A day already begun goes on with the deals it began with.
  const round = resume(saved, fresh);
  const { deals } = round.quiz;
  const { guesses } = round;
  // How many reveals the visitor has read; a day found half played goes on from the next deal.
  const [seen, setSeen] = useState(guesses.length);
  const top = useRef<HTMLDivElement>(null);
  // Also when he came from another day's result: the link he pressed is gone.
  const moved = useRef(Boolean(useLocation().state?.fromResult));
  useEffect(() => {
    // The button that was pressed is gone: take the keyboard and the screen reader to what replaced it.
    if (moved.current) top.current?.focus();
  }, [seen, guesses.length]);

  const guess = (g: number) => {
    moved.current = true;
    const all = addGuess(load(), round, g);
    save(all);
    setSaved(all);
  };
  const next = () => {
    moved.current = true;
    setSeen(guesses.length);
  };
  const revealing = guesses.length > seen;
  const at = revealing ? guesses.length - 1 : seen;
  const done = !revealing && at >= deals.length;

  return (
    <section className="card">
      <ol className="qz-dots" aria-label="Deals so far">
        {deals.map((d, i) => {
          const w = i < guesses.length ? winner(guesses[i], d) : null;
          return <li key={d.contract_id} className={`${w ? `qz-${w}` : ""}${i === at ? " qz-now" : ""}`} aria-current={i === at ? "step" : undefined}>{w && <span aria-hidden="true">{{ you: "✓", model: "✕", tie: "=" }[w]}</span>}<span className="visually-hidden">Deal {i + 1}: {w ? { you: "you were closer", model: "the model was closer", tie: "tie" }[w] : "not played"}</span></li>;
        })}
      </ol>
      <div ref={top} tabIndex={-1} className="qz-stage">
        {done ? <Result round={round} saved={saved} /> : (
          <>
            <Clues d={deals[at]} n={at + 1} of={deals.length} named={revealing} />
            {revealing
              ? <Reveal d={deals[at]} guess={guesses[at]} last={at === deals.length - 1} onNext={next} />
              : <Guess key={at} onGuess={guess} />}
          </>
        )}
      </div>
    </section>
  );
}

function Clues({ d, n, of, named }: { d: QuizDeal; n: number; of: number; named: boolean }) {
  const age = ageAt(d.birth_date, d.signed);
  return (
    <>
      {named ? (
        <h2 className="qz-name">
          <Avatar url={d.headshot_url} first={d.first_name} last={d.last_name} />
          <Link to={`/players/${d.player_id}`}>{d.first_name} {d.last_name}</Link>
          {d.signing_team_abbrev && <span className="muted">signed with {d.signing_team_abbrev}</span>}
        </h2>
      ) : <h2>Deal {n} of {of}: {positionName(d.position).toLowerCase()}{age !== null && `, ${age} years old`}</h2>}
      <p className="qz-facts">
        Signed in {new Date(`${d.signed}T12:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" })} for{" "}
        <strong>{d.term} {d.term === 1 ? "year" : "years"}</strong> as {d.fa_status === "UFA" ? "an unrestricted" : "a restricted"} free agent.
        {d.salary_cap && <> The team salary cap was {moneyShort(d.salary_cap)} when the deal began.</>}
      </p>
      <table className="table qz-stats">
        <thead><tr><th>Season</th><th className="num">GP</th><th className="num">G</th><th className="num">A</th><th className="num">P</th><th className="num">Ice time</th></tr></thead>
        <tbody>
          {d.seasons.map((s) => (
            <tr key={s.season_id}>
              <td>{season(s.season_id)}</td><td className="num">{s.games_played}</td><td className="num">{s.goals ?? "–"}</td><td className="num">{s.assists ?? "–"}</td>
              <td className="num">{s.points ?? "–"}</td><td className="num">{toi(s.toi_per_game_sec)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Guess({ onGuess }: { onGuess: (g: number) => void }) {
  const [amount, setAmount] = useState(START);
  const move = (by: number) => setAmount((a) => Math.min(HIGHEST, Math.max(LOWEST, a + by)));
  return (
    <form className="qz-guess" onSubmit={(e) => { e.preventDefault(); onGuess(amount); }}>
      <label htmlFor="qz-amount">Your guess, a year</label>
      <output htmlFor="qz-amount" className="qz-amount">{`$${(amount / 1e6).toFixed(1)}M`}</output>
      <div className="qz-slide">
        <button type="button" className="btn-ghost" aria-label="$100K less" onClick={() => move(-STEP)}>−</button>
        <input
          id="qz-amount" type="range" min={LOWEST} max={HIGHEST} step={STEP} value={amount}
          aria-valuetext={money(amount)} style={{ "--p": (amount - LOWEST) / (HIGHEST - LOWEST) } as CSSProperties}
          onChange={(e) => setAmount(Number(e.target.value))}
        />
        <button type="button" className="btn-ghost" aria-label="$100K more" onClick={() => move(STEP)}>+</button>
      </div>
      <button type="submit" className="qz-go">Lock it in</button>
    </form>
  );
}

function Reveal({ d, guess, last, onNext }: { d: QuizDeal; guess: number; last: boolean; onNext: () => void }) {
  const w = winner(guess, d);
  const model = modelGuess(d);
  const most = Math.max(guess, model, Number(d.cap_hit));
  const row = (label: string, amount: number, kind: string, note?: string) => (
    <div className={`qz-row qz-row-${kind}`}>
      <dt>{label}</dt>
      <dd><span className="qz-bar" aria-hidden="true"><span style={{ "--w": amount / most } as CSSProperties} /></span><strong>{money(amount)}</strong>{note && <span className="muted">{note}</span>}</dd>
    </div>
  );
  return (
    <div className="qz-reveal">
      <p className={`qz-verdict qz-text-${w}`}>{w === "tie" ? "Equally close" : w === "you" ? "You were closer" : "The model was closer"}</p>
      <dl>
        {row("Real deal", Number(d.cap_hit), "real")}
        {row("You", guess, "you", offBy(guess, d))}
        {row("Model", model, "model", offBy(model, d))}
      </dl>
      <button type="button" className="qz-go" onClick={onNext}>{last ? "See the result" : "Next deal"}</button>
    </div>
  );
}

function Result({ round, saved }: { round: Round; saved: Saved }) {
  const { quiz, guesses } = round;
  const s = score(guesses, quiz.deals);
  const t = tally(saved);
  const [copied, setCopied] = useState<boolean | null>(null);
  const share = () => {
    const text = shareText(quiz, guesses);
    if (!navigator.clipboard) return setCopied(false);
    navigator.clipboard.writeText(text).then(() => setCopied(true), () => setCopied(false));
  };
  const earlier = quiz.day > quiz.first_day ? dayBefore(quiz.day) : null;
  return (
    <div className="qz-result">
      <h2>{verdict(s)}</h2>
      <p>
        On average you were <strong>{moneyShort(s.yourMiss / guesses.length)}</strong> off, the model{" "}
        <strong>{moneyShort(s.modelMiss / guesses.length)}</strong>.
        {t.played > 1 && <> You have won {t.won} of {t.played} games{t.tied > 0 && ` and tied ${t.tied}`}.</>}
      </p>
      <div className="qz-actions">
        <button type="button" className="qz-go" onClick={share}>Copy the result</button>
        {earlier && <Link className="btn-link" to={`/quiz?day=${earlier}`} state={{ fromResult: true }}>{quiz.day === quiz.today ? "Play yesterday's" : "Play the day before"}</Link>}
        {quiz.day !== quiz.today && <Link className="btn-link" to="/quiz" state={{ fromResult: true }}>Today's game</Link>}
        <span role="status" className="muted">{copied === true ? "Copied, without the answers." : copied === false ? "Your browser did not allow copying." : ""}</span>
      </div>
      <ul className="qz-list">
        {quiz.deals.map((d, i) => {
          const w = winner(guesses[i], d);
          return (
            <li key={d.contract_id} className={`qz-line-${w}`}>
              <Link to={`/players/${d.player_id}`}>{d.first_name} {d.last_name}</Link>
              <strong>{money(d.cap_hit)}</strong>
              <span className="muted">You {moneyShort(guesses[i])}, model {moneyShort(modelGuess(d))}. {w === "tie" ? "Tie." : w === "you" ? "Your point." : "The model's point."}</span>
            </li>
          );
        })}
      </ul>
      {quiz.day === quiz.today && <p className="muted">The next five come at {new Date(`${quiz.day}T08:00:00Z`).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} your time.</p>}
    </div>
  );
}

