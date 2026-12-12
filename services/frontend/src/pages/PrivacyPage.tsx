export function PrivacyPage() {
  return (
    <article className="card prose">
      <h1>Privacy</h1>
      <p className="muted">
        This is a personal, non-commercial site. It has no user accounts, no advertising and no tracking.
      </p>

      <h2>What this site stores</h2>
      <ul>
        <li>
          No cookies of our own and no analytics. Your filters live in the page address, not on our server.
          Cloudflare may set a short-lived security cookie to tell people from bots.
        </li>
        <li>
          The web server keeps a short technical log of requests (address, time, page requested) to keep the site
          running and to stop abuse. The log is kept only for a limited time: old entries are overwritten automatically as new ones arrive.
        </li>
      </ul>

      <h2>Services that see your request</h2>
      <ul>
        <li>
          <a href="https://www.cloudflare.com/privacypolicy/" target="_blank" rel="noreferrer">Cloudflare</a> delivers
          and protects the site, so it handles every request.
        </li>
        <li>
          Player photos and team logos load from the NHL's servers, and some photos from{" "}
          <a href="https://commons.wikimedia.org/" target="_blank" rel="noreferrer">Wikimedia Commons</a>. Those
          servers see your address when the picture loads, as with any picture on the web.
        </li>
      </ul>

      <h2>Questions</h2>
      <p>
        Ask through the project's{" "}
        <a href="https://github.com/KosolaVille/nhl-contract-analysis/issues" target="_blank" rel="noreferrer">
          GitHub issues
        </a>
        .
      </p>
    </article>
  );
}
