import { gradeClass } from "../format";

export function GradeBadge({ grade, size = "sm", title }: { grade: string; size?: "sm" | "lg"; title?: string }) {
  return (
    <span className={`grade ${gradeClass(grade)} grade-${size}`} title={title ?? `Contract grade ${grade}`}>
      {grade}
    </span>
  );
}
