export function PrivacyPage() {
  return (
    <>
      <header className="page-head">
        <h1>Privacy</h1>
        <p className="muted">
          This is a personal, non-commercial site. It has no user accounts, no advertising and no tracking.
        </p>
      </header>
      <article className="card prose">
        <h2>What this site stores</h2>
        <ul>
          <li>
            No cookies of our own and no analytics. Your filters live in the page address, not on our server.
            Cloudflare may set a short-lived security cookie to tell people from bots.
          </li>
          <li>
            If you play Beat the model, your guesses are saved in your own browser so that you can see your results
            later. They are never sent to us, and clearing the site's data in your browser removes them.
          </li>
          <li>
            Our server does not store visitors' IP addresses. It keeps only error messages, which show Cloudflare's
            addresses, not yours. To slow down abuse, the server counts requests per address in memory for a few
            seconds; nothing of it is written down.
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

        <h2>Who runs this site</h2>
        <p>
          FairPuck is run by a hockey fan from Finland, who is responsible for this site. Contact:{" "}
          <a href="mailto:contact@fairpuck.com">contact@fairpuck.com</a>.
        </p>
        <p>
          The little processing there is rests on legitimate interest: keeping the site running and safe. If you
          think your data is handled wrongly, you can complain to the Finnish Data Protection Ombudsman at{" "}
          <a href="https://tietosuoja.fi/en" target="_blank" rel="noreferrer">tietosuoja.fi</a>.
        </p>
      </article>
    </>
  );
}
