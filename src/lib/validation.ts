import { z } from "zod";
import i18n from "@/i18n";

// Messages are functions, so that they follow the language in use.
const required = () => i18n.t("validation.required");
const tooLong = (max: number) => () => i18n.t("validation.tooLong", { max });

export const requiredText = (max = Infinity) =>
  z.string().trim().min(1, { error: required }).max(max, { error: tooLong(max) });

export const optionalText = (max: number) => z.string().trim().max(max, { error: tooLong(max) });

/** Spaces count in a password. */
export const existingPassword = z.string().min(1, { error: required });
export const newPassword = existingPassword
  .min(6, { error: () => i18n.t("validation.tooShort", { min: 6 }) })
  .max(128, { error: tooLong(128) });

// The rule that browsers apply to <input type="email">.
export const email = requiredText().regex(z.regexes.html5Email, {
  error: () => i18n.t("validation.email"),
});

export const httpUrl = requiredText(512).refine(
  (value) => /^https?:\/\//i.test(value) && URL.canParse(value),
  { error: () => i18n.t("validation.url") },
);

/** A number as it was typed. */
export function numberText(
  min: number,
  max: number,
  { optional = false, decimal = false }: { optional?: boolean; decimal?: boolean } = {},
) {
  return (optional ? z.string().trim() : requiredText()).refine(
    (value) => {
      if (!value) return true;
      const number = Number(value);
      return number >= min && number <= max && (decimal || Number.isInteger(number));
    },
    { error: () => i18n.t(decimal ? "validation.number" : "validation.integer", { min, max }) },
  );
}
