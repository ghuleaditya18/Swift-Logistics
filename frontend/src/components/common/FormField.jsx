import { useId } from "react";

function FieldWrapper({
  id,
  label,
  required,
  error,
  hint,
  children,
}) {
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;

  const describedBy = [
    hint ? hintId : null,
    error ? errorId : null,
  ]
    .filter(Boolean)
    .join(" ") || undefined;

  return (
    <div className="form-field">
      {label && (
        <label className="form-field__label" htmlFor={id}>
          {label}
          {required && (
            <span className="form-field__required" aria-hidden="true">
              {" "}
              *
            </span>
          )}
        </label>
      )}

      {children({ describedBy })}

      {hint && !error && (
        <span id={hintId} className="form-field__hint">
          {hint}
        </span>
      )}

      {error && (
        <span id={errorId} className="form-field__error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}

export function TextInput({
  id: providedId,
  name,
  label,
  type = "text",
  required = false,
  error,
  hint,
  className = "",
  ...props
}) {
  const generatedId = useId();
  const id = providedId || name || generatedId;

  return (
    <FieldWrapper
      id={id}
      label={label}
      required={required}
      error={error}
      hint={hint}
    >
      {({ describedBy }) => (
        <input
          id={id}
          name={name}
          type={type}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={describedBy}
          className={`form-control ${error ? "form-control--error" : ""} ${className}`}
          {...props}
        />
      )}
    </FieldWrapper>
  );
}

export function SelectInput({
  id: providedId,
  name,
  label,
  options = [],
  placeholder = "Select an option",
  required = false,
  error,
  hint,
  className = "",
  ...props
}) {
  const generatedId = useId();
  const id = providedId || name || generatedId;

  return (
    <FieldWrapper
      id={id}
      label={label}
      required={required}
      error={error}
      hint={hint}
    >
      {({ describedBy }) => (
        <select
          id={id}
          name={name}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={describedBy}
          className={`form-control ${error ? "form-control--error" : ""} ${className}`}
          {...props}
        >
          <option value="">{placeholder}</option>

          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </FieldWrapper>
  );
}

export function TextArea({
  id: providedId,
  name,
  label,
  required = false,
  error,
  hint,
  className = "",
  rows = 4,
  ...props
}) {
  const generatedId = useId();
  const id = providedId || name || generatedId;

  return (
    <FieldWrapper
      id={id}
      label={label}
      required={required}
      error={error}
      hint={hint}
    >
      {({ describedBy }) => (
        <textarea
          id={id}
          name={name}
          rows={rows}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={describedBy}
          className={`form-control form-control--textarea ${error ? "form-control--error" : ""} ${className}`}
          {...props}
        />
      )}
    </FieldWrapper>
  );
}