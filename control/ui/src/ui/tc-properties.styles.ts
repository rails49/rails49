import { css } from "lit";

/** The properties dialog (`tc-properties`). */
export const propertiesStyles = css`
  sl-input,
  sl-select {
    display: block;
    margin-bottom: 0.7rem;
  }

  /* A group of boxes, its legend set as the label of a field is. */
  fieldset {
    margin: 0 0 0.7rem;
    padding: 0;
    border: none;
  }

  legend {
    margin-bottom: var(--sl-spacing-3x-small);
    padding: 0;
    font-size: var(--sl-input-label-font-size-medium);
    color: var(--sl-input-label-color);
  }

  fieldset sl-checkbox {
    margin-right: 1rem;
  }

  h3 {
    margin: 1rem 0 0.4rem;
    font-size: 0.75rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--hint);
  }

  /* A text widget's Default: the buttons that put its codes in, and its
     preview, bold and coloured as on a run (#1280) in HTML's own terms —
     the run view's rules set SVG fill. */
  .codes {
    display: flex;
    gap: 0.4rem;
    margin: -0.3rem 0 0.7rem;
  }

  .preview {
    margin: 0 0 0.7rem;
  }

  .preview .bold {
    font-weight: 700;
  }

  .preview .red {
    color: var(--red);
  }

  .preview .amber {
    color: var(--amber);
  }

  .preview .green {
    color: var(--green);
  }

  .hint {
    margin: 0 0 0.5rem;
    color: var(--hint);
  }
`;
