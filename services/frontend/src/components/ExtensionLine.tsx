import type { Extension } from "../api";
import { money, season } from "../format";

/** "Extended to 2034-35, $8.5M": the deal already signed for after the current one. On phones the
 * contract tables hide the end-of-contract column, so `phone` repeats the line under the name. */
export function ExtensionLine({ extension: e, phone = false }: { extension: Extension | null; phone?: boolean }) {
  if (!e) return null;
  return (
    <span className={`ext-line${phone ? " only-sm" : ""}`} title={`${e.length_years}-year extension from ${season(e.start_season)}`}>
      Extended to {season(e.end_season)}, {money(e.cap_hit)}
    </span>
  );
}
