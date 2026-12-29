import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { TodoEditor } from "@/components/todos/todo-editor";
import { Button } from "@/components/ui/button";
import { api, getApiError } from "@/lib/api";
import type { TodoItem, TodoList } from "@/types/api";

export default function TodoEditorPage() {
  const { todoId } = useParams();
  return <Editor key={todoId ?? "new"} todoId={todoId} />;
}

function Editor({ todoId }: { todoId?: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [params] = useSearchParams();
  const defaultListId = params.get("list_id");
  const defaultDueDate = params.get("due_date");

  const [todo, setTodo] = useState<TodoItem>();
  const [lists, setLists] = useState<TodoList[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<TodoList[]>("/todo-lists", { signal: controller.signal })
      .then(({ data }) => setLists(data))
      .catch(() => {
        // optional lists
      });
    if (todoId) {
      api
        .get<TodoItem>(`/todos/${encodeURIComponent(todoId)}`, { signal: controller.signal })
        .then(({ data }) => setTodo(data))
        .catch((err) => {
          if (!controller.signal.aborted) setError(getApiError(err, t("todos.loadFailed")));
        });
    }
    return () => controller.abort();
  }, [todoId, t]);

  function backToList() {
    if (state?.from === "/todos") void navigate(-1);
    else void navigate("/todos", { replace: true });
  }

  if (todoId && !todo) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 text-sm text-muted-foreground">
        <p role="status">{error || t("todos.loadingList")}</p>
        <Button variant="outline" onClick={backToList}>
          {t("todos.backToList")}
        </Button>
      </div>
    );
  }

  return (
    <TodoEditor
      page
      todo={todo}
      lists={lists}
      defaultListId={defaultListId}
      defaultDueDate={defaultDueDate}
      onCancel={backToList}
      onSaved={backToList}
    />
  );
}
