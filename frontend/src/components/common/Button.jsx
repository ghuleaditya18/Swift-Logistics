import { LoaderCircle } from "lucide-react";

function Button({
  children,
  variant = "primary",
  size = "medium",
  loading = false,
  disabled = false,
  type = "button",
  className = "",
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`app-button app-button--${variant} app-button--${size} ${className}`}
      {...props}
    >
      {loading && (
        <LoaderCircle
          size={16}
          aria-hidden="true"
          className="app-button__spinner"
        />
      )}

      {children}
    </button>
  );
}

export default Button;
