import { useEffect, useId, useState } from "react";
import type { z } from "zod";

type Errors<T> = Partial<Record<keyof T & string, string | null>>;

function findErrors<T>(schema: z.ZodType<unknown, T>, values: T): Errors<T> {
  const errors: Errors<T> = {};
  for (const { path, message } of schema.safeParse(values).error?.issues ?? []) {
    errors[path[0] as keyof T & string] ??= message;
  }
  return errors;
}

/**
 * Checks the values of a form with zod and gives the props for the shadcn/ui field components:
 *
 *   <Field {...form.group("name")}>
 *     <Input {...form.field("name")} />
 *     <FieldError {...form.error("name")} />
 *   </Field>
 *
 * Errors show up once `validate` has failed, and then follow what is typed.
 * `serverErrors` are answers of the server that belong to one field.
 */
export function useValidation<T extends Record<string, unknown>>(
  schema: z.ZodType<unknown, T>,
  values: T,
  serverErrors: Errors<T> = {},
) {
  const id = useId();
  const [failed, setFailed] = useState<{ names: string[] } | null>(null);
  const found: Errors<T> = failed ? findErrors(schema, values) : {};

  const message = (name: keyof T & string) =>
    (failed && (!failed.names.length || failed.names.includes(name)) && found[name]) ||
    serverErrors[name] ||
    null;

  useEffect(() => {
    if (!failed) return;
    const first = document.querySelector<HTMLElement>(`[data-form="${id}"][aria-invalid="true"]`);
    first?.closest("details")?.setAttribute("open", "");
    first?.focus();
  }, [failed, id]);

  return {
    /** Checks all fields, or only the given ones. Goes to the first field with an error. */
    validate(...names: Array<keyof T & string>) {
      const errors = findErrors(schema, values);
      const valid = names.length
        ? names.every((name) => !errors[name])
        : Object.keys(errors).length === 0;
      if (!valid) setFailed({ names });
      else if (!names.length) setFailed(null);
      return valid;
    },
    /** Checks the given fields without showing errors. */
    valid(...names: Array<keyof T & string>) {
      const errors = findErrors(schema, values);
      return names.every((name) => !errors[name]);
    },
    reset: () => setFailed(null),
    group: (name: keyof T & string) => ({ "data-invalid": message(name) ? true : undefined }),
    field: (name: keyof T & string) => ({
      "data-form": id,
      "aria-invalid": message(name) ? true : undefined,
      "aria-describedby": message(name) ? `${id}-${name}` : undefined,
    }),
    error: (name: keyof T & string) => ({
      id: `${id}-${name}`,
      className: "text-xs",
      children: message(name),
    }),
  };
}

type Form = ReturnType<typeof useValidation>;

/** For a component that shows one field of the form of its parent. */
export interface FieldValidation {
  group?: ReturnType<Form["group"]>;
  field?: ReturnType<Form["field"]>;
  error?: ReturnType<Form["error"]>;
}
