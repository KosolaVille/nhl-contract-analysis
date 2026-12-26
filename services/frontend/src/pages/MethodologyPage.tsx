import { Link } from "react-router-dom";
import { getCached, useApi, type ModelInfo } from "../api";
import { season } from "../format";

export function MethodologyPage() {
  const info = useApi("model", () => getCached<ModelInfo>("/model"));
  const m = info.data;
  return (
    <>
      <header className="page-head">
        <h1>How the contract value model works</h1>
        <p className="muted">
          The model asks one question: what is this player's on-ice impact worth, at the price the league usually pays
          for that impact? It is a transparent, explainable regression model, rebuilt whenever new contracts or stats arrive.
          How close it gets is on <Link to="/accuracy">How accurate is the model?</Link>
        </p>
      </header>
      <article className="card prose">
        <h2>1. Goals above replacement (GAR)</h2>
        <p>
          Each skater season is split into components measured in goals: even-strength offense and defense, finishing,
          power play, penalty kill, penalties drawn and taken, takeaways and giveaways, and for defensemen high-danger
          defense, shot blocks and tough minutes. Replacement level is the production of players outside each team's
          top 12 forwards and top 6 defensemen, so a replacement-level player is worth the league minimum.
        </p>

        <h2>2. Projection</h2>
        <p>
          The next season is projected from the three previous seasons (weighted toward the most recent), with each
          component shrunk toward the position average according to how repeatable it has proven to be. Defense
          components shrink more than offense. Projected ice time comes from the same seasons.
        </p>
        <p>
          During a season the rating comes from a full-season projection in which this season counts as much as the
          share of it the player has played, so a player back from injury is judged on what he is expected to do. The
          goals earned so far are shown beside it. For players aged 35 and over, this season counts twice as much and
          is not shrunk toward the average, except for finishing luck and the penalty balance.
        </p>

        <h2>3. Price per goal</h2>
        <p>
          A price is fitted separately for forwards and for defensemen on UFA and RFA contracts (entry-level deals excluded): the share of the salary cap above the minimum paid per projected goal, at the moment of signing.        An RFA term captures how much cheaper restricted free agents sign for; it is shown as the RFA saving.
        </p>

        <p>
          <strong>Defensemen are also priced on their minutes.</strong> GAR sees little of what a defensive defenseman does, so
          on goals alone many first-pair defenders read as worth the minimum. Their price therefore has two more terms, fitted on
          the same contracts: even-strength time beyond the 14 minutes a game a third-pair defenseman gets, and short-handed
          time. Tested on contracts the model had not seen, this cut the typical miss for defensemen by about a quarter. The
          minutes show what coaches trust a player with, not how well he defends, so a player his coach overrates
          is overrated here too. Forwards are priced on GAR alone.
        </p>

        <h2>4. Value, range and rating</h2>
        <p>
          Value = league minimum + price × projected GAR, plus the price of his projected minutes for a defenseman. The 90%
          range comes from the projection errors measured in the backtest. Ratings compare each player with his own position:
        </p>
        <ul>
          <li><strong>Bargain</strong>: surplus in the top 10% of the position, at least $2M, and at least 60% likely to be worth the cap hit.</li>
          <li><strong>Good value</strong>: not in the top 10%, but a surplus of at least $2M that is at least 60% likely.</li>
          <li><strong>Overpay</strong>: surplus in the bottom 10% and at least 60% likely to be worth less than the cap hit.</li>
          <li><strong>Dead money</strong>: at least 60 % likely to be at or below replacement level (for a defenseman, minutes included) while paid more than twice the minimum.</li>
          <li><strong>Fair</strong>: everything else.</li>
        </ul>
        <p>
          <strong>Views.</strong> <em>Whole contract</em> (the default) asks whether the whole deal is good: the
          seasons already played under it as they happened, plus every remaining season as projected with the aging
          curve, each priced at its own cap, shown per season so long and short deals compare. <em>Projection</em> asks what the player is worth this season, blending this season with
          the last three. <em>This season</em> asks whether the team is getting its money's worth right now: only this
          season's own play, scaled to a full season at its pace, with no history. It appears once a player has played a
          quarter of his usual ice time. <em>Contract so far</em> asks whether the deal has paid off: the seasons played
          under it, as they happened, each priced at its own cap with today's price per goal, shown per season. A season
          without NHL games (usually out injured, with the cap relief that brings) is left out, and Dead money there
          needs at least one goal a season below replacement. Ratings are computed separately in each view with the same
          rules.
        </p>

        <h2>5. Break-even</h2>
        <p>
          For every remaining season the model shows the GAR the contract needs to be fair, for a defenseman on top of his minutes (with official caps, then
          +5% a year), the points, goals and assists that typically come with it, and the expected path as he
          ages. That path is fitted on how earlier players did up to five years after the model's projection, separately for forwards and defensemen;
          those who had left the league count as zero. "Similar players" are skaters of the same position, within a year of age and two goals of
          GAR; the share is shown only when there are at least 10 of them.
        </p>

        <h2>6. Backtest</h2>
        <p>
          Every logic is tested by projecting seasons 2018-19 to 2025-26 from the three seasons before each. A new
          logic is used only if it beats the current model in at least 5 of the 8 seasons. Logics that have not
          passed stay out of the public numbers.
        </p>

        <h2 id="next-contract">7. Next contract (upcoming free agents)</h2>
        <p>
          For every player whose contract ends this season the model gives two numbers; this is how they are made for skaters.{" "}
          <em>Deserved</em> is what his play and his job are worth. The model forecasts his GAR for each of the next
          seasons from what players of his age, level, production and health did next, counting a missed season as zero.
          It then prices that GAR, and the minutes his coach gives him at even strength and short-handed, at what signed
          deals pay for them, with no RFA discount. Ice time is included because GAR misses much of what a defensive
          defenseman does; points are left out of the price.
        </p>
        <p>
          The very best players get a <strong>superstar premium</strong> on top. Free agents who stand far above both their own
          position and the whole league have been paid more than a straight price per goal explains, because one lineup spot
          can hold only one player. The premium starts at one and a half standard deviations above both groups, grows from there
          at the rate signed stars were paid, and never goes past the best star in those deals. It is full up to age 32
          and gone at 34. Restricted free agents can get it too, because deserved never counts an RFA discount. Everyone below that line keeps exactly the number he would have without it.
        </p>
        <p>
          The average annual value is worked out for every term from one to seven years, the longest a team can re-sign its
          own player for since September 2026 (six with a new team), never above the maximum contract (20% of the first
          season's cap). The model suggests the longest term whose last year is still worth at least three quarters of the
          average, measured as a share of each season's cap, and that ends by the season he plays at 37. Smaller deals are
          kept shorter: a player worth about the minimum gets one year. Those limits are a judgement, not a fitted number.
        </p>
        <p>
          <em>Likely</em> is what the market will probably pay. It is fitted to signed UFA and RFA deals in two steps: first the
          length players of his age, production, role, health and status sign for, then the price of a deal of that
          length, as a share of the cap in its first season. Players of about 38 get at most two years and those of 40 one,
          because longer deals at that age hardly exist. One-year deals from the age of 35 often pay little in salary and most
          in performance bonuses, which the cap hit leaves out. The likely number counts three quarters of the most a player
          can earn in them, a judgement: most are for games played, the rest for the team's playoffs. Longer deals cost more a year, and the best players' prices
          have climbed since the cap started to jump in 2025. The difference between the two numbers is what the market
          is likely to over- or underpay; for an RFA a positive difference is the RFA discount.
        </p>
        <p>
          <em>Same team</em> and <em>new team</em> split the likely deal in two. For a UFA the difference comes from comparing
          signed deals of similar players of the same length: those who stayed took a few percent less a year and signed for
          longer. A new team can offer six years at most. The difference is an average, and knowing the team does not make the
          likely number itself more accurate, so one player's discount can be much bigger or nothing at all. A
          team that cannot agree with an RFA usually trades him while his rights are worth something: about a quarter of RFA
          deals were signed with a team that had just traded for him, for about the same money, so the likely deal holds
          there too. The <em>offer sheet</em> number is a rough guess:
          it has to beat what his own team is willing to match, so it is set 40% above the likely deal of the same length (never above the maximum contract), from the very few signed
          in recent years. It is shown only for players likely to get at least 4% of the cap.
        </p>
        <p>
          <em>Reported talks</em>. Signed deals cannot know that a star has already said no to an offer. When the press reports
          what a player has turned down, his likely deal is the model's guess with everything below that offer ruled out, and
          everything above his own ask or the maximum contract. If both sides have named the same length, that length is
          used. The rule is the same for everyone, the sources are on the player page, and the reports are rumours, not
          contracts. They never touch the deserved number or the model's test.
        </p>
        <p>
          The likely number is tested the way it is used: every deal signed since the summer of 2024 is predicted only from
          deals signed in earlier months. If that does not beat the average of the ten most similar deals, both numbers
          fall back to the older, simpler version, and the likely number is hidden if even the similar deals lose to a plain market price. The rough range on the player page is where half of the tested deals landed. The typical miss is about a million dollars a year, and stars are the hardest, because few deals of
          their size exist. The similar deals on the player page are there for context.
        </p>

        <h3>Goalies on the list</h3>
        <p>
          Goalies need their own rules, because most of the swing in a goalie's results from one season to
          the next is chance. <em>Deserved</em> starts from his results over this season and the last three, pulled toward the league
          average by how little they predict. From there two things fade year by year, as they have for goalies since
          2008-09: how much he plays (goalies who lost their job count as zero) and how much his level still tells. The
          price per goal comes from signed goalie deals. The model offers a goalie at most three years, or five if he is
          under 27 in the first season and projected above average. Those limits are a judgement, not a fitted number.
        </p>
        <p>
          <em>Likely</em> for a goalie is a formula fitted to signed goalie deals: workload, level, age and RFA status. It
          is shown only while it predicts each goalie's deal, from the other goalies' deals, better than the average deal
          of his status and better than a price per goal. It still misses by well over a million dollars a year on
          average, so treat it as a rough guess. The aging of goalies on this list is separate from the contract values elsewhere on
          the site, which keep a goalie's projection flat.
        </p>

        <h2>8. Goalies</h2>
        <p>
          A goalie is measured on goals saved above expected (GSAx): the expected goals of the shots he faced minus the
          goals he allowed, split into low-, medium- and high-danger shots. Replacement level is the goalies outside each
          team's top two by ice time, so GAR is what he saved beyond them on the same shots. Save rates are noisy, so each
          danger level is pulled strongly toward the league rate: the pull is worth as many shots as the spread of save
          rates beyond chance implies, and its strength is chosen in the backtest. How much he will play is projected
          from his share of a team's shots in each of the last three seasons, fitted on how much goalies went on to play:
          busy starters tend to lose some work, and goalies who played little tend to gain some. Goalies get their own price per goal from
          goalie contracts (the forwards' price if there are too few). Wins are shown at about six goals a win. Their range also covers how much a goalie will play, which is hard to foresee. Goalie values are published only while the goalie
          projection beats the league rate in at least 5 of the 8 backtest seasons.
        </p>

        <h2>Limits</h2>
        <p>
          In contract values goalies have no age curve yet: their projection stays flat over the contract. Players without NHL history are not valued. Contracts come from team
          announcements and news reports and are reviewed by hand before they are used.
        </p>

        {m && (
          <p className="source">
            Model updated {new Date(m.built_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })} for{" "}
            {season(m.season_id)}: price fitted on {m.n_market_contracts} contracts, {m.n_valued} contracts valued. Advanced
            stats courtesy of MoneyPuck.com.
          </p>
        )}
      </article>
    </>
  );
}
