import { Suspense } from "react";
import TasksView from "@/features/tasks/tasks-view";

export default function TasksPage() {
  // `TasksView` reads the query string, which Next wants under a boundary.
  return (
    <Suspense>
      <TasksView />
    </Suspense>
  );
}
