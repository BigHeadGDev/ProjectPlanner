import type { Task } from "./editor";
export const states = [
  "예정",
  "진행 중",
  "확인 필요",
  "검토 중",
  "완료",
  "보류",
  "취소",
];
export const display = (s: string) => (s === "예정" ? "미시작" : s);
export const options = {
  status: states,
  priority: ["긴급", "높음", "보통", "낮음"],
  kind: ["필수", "선택", "후보"],
};
export const sorts = {
  position: "수동 순서",
  code: "작업 ID",
  title: "이름",
  status: "상태",
  priority: "중요도",
  updated_at: "최근 수정",
  created_at: "생성 시각",
  completed_at: "완료 시각",
};
export type Sort = keyof typeof sorts;
const collator = new Intl.Collator("ko", {
  numeric: true,
  sensitivity: "base",
});
export function compare(key: Sort) {
  return (a: Task, b: Task) => {
    switch (key) {
      case "position":
        return a.position - b.position;
      case "code":
      case "title":
        return collator.compare(a[key], b[key]);
      case "status":
      case "priority":
        return options[key].indexOf(a[key]) - options[key].indexOf(b[key]);
      default:
        return (
          (b[key] ? Date.parse(b[key]) : -Infinity) -
          (a[key] ? Date.parse(a[key]) : -Infinity)
        );
    }
  };
}
export function leaves(items: Task[]) {
  const active = items.filter((t) => !t.deleted_at && t.status !== "취소");
  const parents = new Set(active.map((t) => t.parent_id));
  return active.filter((t) => !parents.has(t.id));
}
export function progress(items: Task[]) {
  const total = items.length,
    done = items.filter((t) => t.status === "완료").length;
  return total
    ? done + "/" + total + " · " + Math.round((done / total) * 100) + "%"
    : "집계 대상 없음";
}
export const tags = (t: Task) => t.tags.split(/[,;#\s]+/).filter(Boolean);
export function reorder(ids: string[], id: string, target?: string) {
  if (id === target) return ids;
  const index = target ? ids.indexOf(target) : ids.length;
  const next = ids.filter((k) => k !== id);
  next.splice(index, 0, id);
  return next;
}
