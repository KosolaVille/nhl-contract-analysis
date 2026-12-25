import { Link } from "react-router-dom";

export function AboutPage() {
  return (
    <>
      <header className="page-head">
        <h1>About FairPuck</h1>
        <p className="muted">A one-person, non-commercial hobby project.</p>
      </header>
      <article className="card prose">
        <p>
          FairPuck is built and maintained by one hockey fan. It estimates what each NHL contract is worth on the ice
          and compares that with the player's cap hit, using public data from the NHL and{" "}
          <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck</a>.
        </p>
        <p>
          It is not a business. There are no ads, no paid features, no user accounts and nothing for sale, and it is
          not affiliated with the NHL, its teams or any player.
        </p>

        <h2>A work in progress</h2>
        <p>
          The data, the model and the pages are updated and improved step by step. Numbers can change as the methods
          get better, and there may still be mistakes. The model is explained in{" "}
          <Link to="/methodology">How it works</Link>.
        </p>

        <h2>Feedback</h2>
        <p>
          Spotted an error or have an idea? Write to{" "}
          <a href="mailto:contact@fairpuck.com">contact@fairpuck.com</a>.
        </p>
      </article>
    </>
  );
}
