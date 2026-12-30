import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { TaskEditor } from "@/components/tasks/task-editor";
import { Button } from "@/components/ui/button";
import { api, getApiError } from "@/lib/api";
import type { TaskItem, TaskProject } from "@/types/api";

export default function TaskEditorPage() {
  const { taskId } = useParams();
  return <Editor key={taskId ?? "new"} taskId={taskId} />;
}

function Editor({ taskId }: { taskId?: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [params] = useSearchParams();
  const queryProjectId = params.get("project_id");
  const queryColumnId = params.get("column_id");

  const [task, setTask] = useState<TaskItem>();
  const [projects, setProjects] = useState<TaskProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.get<TaskProject[]>("/task-projects", { signal: controller.signal }),
      taskId
        ? api.get<TaskItem>(`/tasks/${encodeURIComponent(taskId)}`, { signal: controller.signal })
        : Promise.resolve(null),
    ])
      .then(([projRes, taskRes]) => {
        setProjects(projRes.data);
        if (taskRes) setTask(taskRes.data);
        setLoading(false);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(getApiError(err, t("tasks.loadFailed")));
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [taskId, t]);

  function backToBoard() {
    if (state?.from === "/tasks") void navigate(-1);
    else void navigate("/tasks", { replace: true });
  }

  const resolvedProjectId = task?.project_id ?? queryProjectId ?? projects[0]?.id ?? "";
  const activeProject = projects.find((p) => p.id === resolvedProjectId);

  if (loading || (taskId && !task) || !activeProject) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 text-sm text-muted-foreground">
        <p role="status">{error || t("tasks.loadingBoard")}</p>
        <Button variant="outline" onClick={backToBoard}>
          {t("tasks.backToBoard")}
        </Button>
      </div>
    );
  }

  return (
    <TaskEditor
      page
      task={task}
      projectId={activeProject.id}
      columns={activeProject.columns}
      defaultColumnId={queryColumnId}
      onCancel={backToBoard}
      onSaved={backToBoard}
    />
  );
}
