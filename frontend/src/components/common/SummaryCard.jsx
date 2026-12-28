const TONE_CLASSES = {
  blue: {
    card: "summary-card--blue",
    icon: "summary-card__icon--blue",
  },
  emerald: {
    card: "summary-card--emerald",
    icon: "summary-card__icon--emerald",
  },
  indigo: {
    card: "summary-card--indigo",
    icon: "summary-card__icon--indigo",
  },
  amber: {
    card: "summary-card--amber",
    icon: "summary-card__icon--amber",
  },
  purple: {
    card: "summary-card--purple",
    icon: "summary-card__icon--purple",
  },
};

function SummaryCard({
  title,
  value,
  icon: Icon,
  tone = "blue",
  cardClass = "",
  iconClass = "",
  className = "",
  loading = false,
  compact = false,
}) {
  const palette = TONE_CLASSES[tone] || TONE_CLASSES.blue;

  return (
    <article
      className={`summary-card ${cardClass || palette.card} ${
        compact
          ? "summary-card--compact w-full flex-none gap-3.5! px-3.5! py-2.5! sm:w-fit"
          : ""
      } ${className}`}
    >
      <div className="summary-card__copy">
        <p className="summary-card__title">{title}</p>
        <p className="summary-card__value">
          {loading ? "—" : (value ?? 0)}
        </p>
      </div>

      {Icon && (
        <div
          aria-hidden="true"
          className={`summary-card__icon ${iconClass || palette.icon}`}
        >
          <Icon size={18} strokeWidth={2} />
        </div>
      )}
    </article>
  );
}

export default SummaryCard;
