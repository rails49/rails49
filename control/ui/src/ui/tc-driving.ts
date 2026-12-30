/**
 * One train's driving controls on the throttle view (ui/THROTTLE.md), laid
 * out as `docs/ui/images/throttle-mockup.html` draws a held panel
 * ([#968](https://github.com/rails49/control/issues/968)): the train's
 * picture across the top, and below it two columns — the clock, the blocks
 * the train is at and heading for, the signal it reads, its functions and the
 * stop on the left, and the train's speed, the slider and the brake or
 * reverser under it on the right. The same layout at every width a panel is
 * drawn at, 360–440 px (ADR-0089).
 *
 * `tc-throttle` draws one in each panel whose throttle holds a train
 * (ADR-0089), and each owns its own train's slider and reverser: they are the
 * person's and not the bus's, so they live with the pointer that moves them.
 * Every press names this panel's train and its throttle id and no other, and
 * goes to the app as an event, exactly as the band's power presses do. The
 * picture is the press that opens the panel's train selector
 * (`tc-train-picker`), which gives the train back and takes another:
 * `selector-wanted`, to the panel and not the app (#967).
 *
 * The speed is in the train's frame. The slider runs in whole scale km/h
 * from 0 to the train's top speed (`Cab.top`, #1480) and the reverser gives
 * it its sign: Forward nose first, `+`, Reverse tail first,
 * `−` (GLOSSARY.md, Reverser). `layout` composes the sign each locomotive
 * is given from the train's facing, its leading end and the way round its car
 * is coupled — so
 * one slider drives a top-and-tail set and this sends one number and never a
 * direction for a locomotive (GLOSSARY.md, Throttle). `layout` turns the
 * km/h into each locomotive's own fraction through its speed curve.
 */

import "@shoelace-style/shoelace/dist/components/button/button.js";

import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, query, state } from "lit/decorators.js";

import { watchPicture, type Watching } from "../model/picture.js";
import type { Ahead } from "../model/panel.js";
import { photoUrl, pictureUrl, RETRY_MS } from "../model/store.js";
import { driveRefusal, type Cab, type CabFunction } from "../model/throttle.js";
import type { Aspect } from "../render/artwork.js";
import type { Power, ThrottleExtras } from "../model/trace.js";
import "./tc-clock.js";
import { drivingStyles, TRACK_PAD_PX } from "./tc-driving.styles.js";

/** The slider moved, the brake pressed or let go of, or shunting pressed:
 *  the train it is about, the speed the slider asks for, signed by the reverser, and the
 *  panel's throttle id; `atOnce` true for the stop button, whose `0` is
 *  written without momentum (#1851); `braking` true while the brake is held
 *  and false on the frame that ends the hold (#1916); `shunting` true while
 *  the train's row says it shunts, and on a press of the shunting button
 *  what that asks for (#1917). The view writes nothing itself — the session is the app's, and the app
 *  carries the press there as it carries the band's (ADR-0074's path, ui/THROTTLE.md). */
export interface ThrottleWanted extends ThrottleExtras {
  train: string;
  speed: number;
  throttle: string;
}

/** A function button pressed: the train, the panel's throttle id, the
 *  function by its catalogue name, and `on` the opposite of what the button
 *  shows — the one the app carries to `Session.pressFunction`. */
export interface FunctionWanted {
  train: string;
  throttle: string;
  function: string;
  on: boolean;
}

/** What an arrow key moves it by, in km/h: one step, the whole km/h a person
 *  reads, so the number on screen is what goes on the bus. */
const STEP = 1;

/** What PageUp and PageDown move it by, in km/h. */
const PAGE = 10;

/** The tick marks up the track, one every 5 % of its travel: 0 through 20. */
const TICKS = Array.from({ length: 21 }, (_, at) => at);

/** The signal's lamps, as SBB system L draws them (ADR-0094): a main
 *  signal of two, green above red, and under it its distant signal of four
 *  on a square head, amber top left and top right, green middle right and
 *  bottom left. Each has its head, its colour, its centre and its radius.
 *  The colours are a lamp's and not the page's, so they are the same in
 *  either theme. */
const LAMPS = [
  { head: "main", lamp: "green", x: 26, y: 23, r: 11 },
  { head: "main", lamp: "red", x: 26, y: 53, r: 11 },
  { head: "distant", lamp: "amber", x: 14, y: 93, r: 6 },
  { head: "distant", lamp: "amber", x: 38, y: 93, r: 6 },
  { head: "distant", lamp: "green", x: 38, y: 105, r: 6 },
  { head: "distant", lamp: "green", x: 14, y: 117, r: 6 },
] as const;

/** What a lit lamp of each colour is painted in. */
const COLOUR = { green: "#22c55e", red: "#ef4444", amber: "#f59e0b" } as const;

/** Which lamps each aspect lights, by head and colour: Halt is red with the
 *  distant signal dark, Warnung green over two ambers, Fahrt green over two
 *  greens (ADR-0094). */
const LIT: Record<Aspect, readonly string[]> = {
  stop: ["main red"],
  caution: ["main green", "distant amber"],
  clear: ["main green", "distant green"],
};

/** A train seen from the front, drawn where it has no photo. */
const TRAIN = svg`<svg class="icon" viewBox="0 0 64 64" aria-hidden="true" fill="none"
    stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
  <rect x="15" y="6" width="34" height="40" rx="9" />
  <rect x="21" y="12" width="22" height="13" rx="3" />
  <circle cx="24" cy="36" r="2.4" fill="currentColor" />
  <circle cx="40" cy="36" r="2.4" fill="currentColor" />
  <path d="M22 46 13 58M42 46l9 12M17 53h30" />
</svg>`;

/** ▶, ◀, the stop square and the brake, each 24 units, drawn in the text's
 *  colour. The brake is a wheel with a brake shoe each side. */
const FORWARD = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5 20 12 7 19.5Z" fill="currentColor" /></svg>`;
const REVERSE = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17 4.5 4 12l13 7.5Z" fill="currentColor" /></svg>`;
const SQUARE = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2.5" fill="currentColor" /></svg>`;
const BRAKE = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="5.5" fill="currentColor" />
  <path d="M5.6 5.6A9 9 0 0 0 5.6 18.4M18.4 5.6A9 9 0 0 1 18.4 18.4" fill="none" stroke="currentColor"
    stroke-width="2.6" stroke-linecap="round" /></svg>`;

/** Two arrows, one each way: the picture changes the train. */
const SWAP = svg`<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 7h12l-3-3M17 13H5l3 3" fill="none"
    stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" /></svg>`;

/** The keys that hold the focused brake or a focused momentary button, as
 *  they press any button. */
const HOLD_KEYS: ReadonlySet<string> = new Set([" ", "Enter"]);

/** A drag on the track under way: where the pointer went down, the km/h
 *  the thumb was drawn at then, and the pixels the whole of its travel
 *  spans. */
interface Drag {
  pointer: number;
  y: number;
  from: number;
  span: number;
}

/** What `TcDriving.heldButton` draws: the button's class, its label, whether
 *  it is drawn pressed and is dead, and what a hold's start and its end do. */
interface HeldButton {
  name: string;
  label: string;
  pressed: boolean;
  disabled: boolean;
  hold: () => void;
  letGo: () => void;
}

@customElement("tc-driving")
export class TcDriving extends LitElement {
  static override styles = drivingStyles;

  /** The train this panel drives, as the session last answered for it:
   *  one `state/taken` names this panel's throttle for. Read afresh on every
   *  frame — the bus moves under a person holding a slider. */
  @property({ attribute: false }) cab: Cab | null = null;

  /** The id of the panel's throttle (`Session.throttleFor`), which every
   *  speed and function press names. */
  @property() throttle = "";

  /** Whether a train may move at all, `null` while no session is joined or
   *  before the layout has said (ADR-0041). The controls are dead while it
   *  is anything but `on`, and say which. */
  @property() power: Power | null = null;

  /** Whether a session is joined and answering. A gesture into a socket that
   *  is not there is swallowed, so the controls say so instead. */
  @property({ type: Boolean }) linked = false;

  /** Whether the throttle is the view on screen. The camera car's picture is
   *  drawn only while it is: a view switched away holds no connection to the
   *  camera app. */
  @property({ type: Boolean }) current = false;

  /** The fast clock's time of day, fast seconds since midnight, as
   *  `state/clock` last said it; `null` with no railroad loaded or the
   *  broker not answering (ADR-0090). The station clock draws it. */
  @property({ attribute: false }) clock: number | null = null;

  /** The loaded railroad's name, which the camera app's route is under;
   *  `null` or `""` while none is loaded. */
  @property() railroad: string | null = null;

  /** Where the slider stands, as the person left it: whole km/h from 0. It
   *  is the panel's own and not the bus's — nothing publishes a throttle's
   *  position back — so it is what this shows and, signed, what it last
   *  sent. A top speed lowered under it leaves it where it is until the next
   *  input. */
  @state() private slider = 0;

  /** The reverser: Reverse where `true`, Forward where not. Like the slider
   *  it is the person's, and it sends nothing when it moves. */
  @state() private reverse = false;

  /** The models whose photo did not load, drawn by the train's name. */
  @state() private unseen: ReadonlySet<string> = new Set();

  /** How many times the camera car's picture has been asked for again since
   *  it was first drawn: the `try` that makes each a new request. */
  @state() private attempt = 0;

  /** Whether the picture failed and is waiting `RETRY_MS` to be asked for
   *  again, the thumbnail showing meanwhile. */
  @state() private failed = false;

  /** The timer that asks for it again, `null` while none is set. */
  private retry: ReturnType<typeof setTimeout> | null = null;

  /** The newest frame of the picture, as an object URL; `null` until one
   *  has come, and while the picture is not drawn. */
  @state() private frame: string | null = null;

  /** The stream being read, `null` while none is. */
  private reading: Watching | null = null;

  /** The drag on the track under way, `null` while there is none. */
  private drag: Drag | null = null;

  /** The momentary functions whose button is held now: the train of each,
   *  by the function's name. */
  private held = new Map<string, string>();

  /** The train whose brake is held now, `null` while it is not. */
  @state() private braked: string | null = null;

  /** Whether the pointer last went down on the button under the slider as
   *  the brake: the click that follows it coming up, in the same task, is the
   *  brake's and does not flip the reverser. False again once that task is
   *  over, whether a click came or not. */
  private brakeClick = false;

  /** The root this panel was drawn in, where an off it says as it is removed
   *  still reaches the page: the panel itself is no longer in it then. */
  private home: Node | null = null;

  @query(".track") private track!: HTMLElement | null;

  override willUpdate(changed: Map<string, unknown>): void {
    // The picture no longer wanted: no retry waits, and the next time it is
    // wanted it is asked for afresh.
    if (this.watched === null) this.unwatch();
    if (this.cab?.stopped) this.letGoAtForcedStop();
    // The track is off: nothing is moving, so neither is the slider.
    if (changed.has("power") && this.power === "off") this.slider = 0;
    // The button is dead now, and hears no pointer or key come up.
    if (!this.live || this.cab?.shunting) this.unbraking();
    if (!changed.has("cab")) return;
    const cab = this.cab;
    const was = changed.get("cab") as Cab | null | undefined;
    // A panel draws these afresh for each take, so its train does not change
    // under it; were it to, the slider starts at rest and the reverser at
    // Forward, a position carried over being a speed this one was never
    // driven at.
    if (was?.train !== cab?.train) {
      this.unwatch();
      this.unbraking();
      this.slider = 0;
      this.reverse = false;
      return;
    }
    // The forced stop over, by *Reset* or not: the train stands with no speed
    // asked of it.
    if (was?.stopped && !cab?.stopped) this.slider = 0;
    if (this.braked !== null && cab !== null) this.slowed(cab);
  }

  /** Read the stream the picture is wanted from, and stop reading any
   *  other. In `update` rather than `willUpdate`, so it sees the `attempt`
   *  and `failed` that `willUpdate` has just set. */
  override update(changed: Map<string, unknown>): void {
    this.follow(this.failed ? null : this.watched);
    super.update(changed);
  }

  override connectedCallback(): void {
    super.connectedCallback();
    this.home = this.getRootNode();
    document.addEventListener("visibilitychange", this.hiding);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    document.removeEventListener("visibilitychange", this.hiding);
    this.unwatch();
    this.follow(null);
    this.lettingAll();
    this.home = null;
  }

  /** The page hidden: no key or pointer coming up reaches it, so every hold
   *  ends now. */
  private readonly hiding = (): void => {
    if (document.visibilityState === "hidden") this.lettingAll();
  };

  override render() {
    const cab = this.cab;
    return cab === null ? nothing : this.cabinet(cab);
  }

  /** Whether a gesture can be sent at all: a session that is answering, over
   *  rails a train may move on, and no forced stop on the train. Every
   *  control that would write is dead while it is not (ui/THROTTLE.md). */
  private get live(): boolean {
    return this.still === null && !this.cab?.stopped;
  }

  /** Why nothing can be driven, or `null` where something can
   *  (`model/throttle.ts`). */
  private get still(): string | null {
    return driveRefusal(this.linked, this.power);
  }

  /** *Reset* pressed: the slider to 0 and the stop button's frame, the
   *  reverser left as it is. */
  reset(): void {
    if (this.cab === null || this.still !== null) return;
    this.slider = 0;
    this.ask(this.cab.train, { atOnce: true });
  }

  private cabinet(cab: Cab) {
    const still = this.still;
    return html`
      <!-- // own control: the train picture, which opens the train picker -->
      <button
        class="view"
        aria-label="Choose a train"
        @click=${() => this.say<null>("selector-wanted", null)}
      >
        ${this.frame === null ? this.thumbnail(cab) : this.picture()}
        ${this.frame === null
          ? nothing
          : html`<span class="chip live"><i></i>LIVE</span>`}
        ${this.frame === null && this.drawnAsName(cab)
          ? nothing
          : html`<span class="chip title">${cab.train}</span>`}
        <span class="chip trains">${SWAP}Trains</span>
        ${cab.addresses.length === 0
          ? nothing
          : html`<span class="chip addresses"
              >${cab.addresses.map((one) => `#${one}`).join(" ")}</span
            >`}
      </button>
      <section class=${still === null ? "lower" : "lower dead"}>
        <div class="left">
          <div class="readout">
            <tc-clock .time=${this.clock}></tc-clock>
            ${this.blocks(cab)} ${this.signal(cab)}
          </div>
          ${this.functions(cab)} ${this.stop(cab)}
        </div>
        <div class="right">${this.driving(cab)}</div>
        ${still === null || cab.stopped !== null
          ? nothing
          : html`<p class="still">${still}</p>`}
      </section>
    `;
  }

  /** Whether the train is drawn as its icon and name rather than a photo:
   *  the name is under the icon then, and not laid over it a second time. */
  private drawnAsName(cab: Cab): boolean {
    return cab.photo === null || this.unseen.has(cab.photo);
  }

  /** The train's photo, or a train and its name where the roster does not
   *  have it or the photo does not load — a model with no photo filed answers
   *  404, as the stock screen finds. */
  private thumbnail(cab: Cab) {
    const model = cab.photo;
    if (model === null || this.unseen.has(model)) {
      return html`<span class="thumbnail name">${TRAIN}<span>${cab.train}</span></span>`;
    }
    return html`<img
      class="thumbnail"
      src=${photoUrl(model)}
      alt=${cab.train}
      @error=${() => (this.unseen = new Set([...this.unseen, model]))}
    />`;
  }

  /**
   * The camera car's live picture, in the thumbnail's place, while all three
   * hold: this view is current, `state/taken` names this panel's throttle
   * for the train, and the train
   * carries a camera. Otherwise the page holds no connection to the camera
   * app (ui/THROTTLE.md). A stream that fails, ends or stalls takes it away
   * (`model/picture.ts`), and the thumbnail shows until it is asked for again
   * `RETRY_MS` later under a new `try`. Called once a frame has come.
   */
  private picture() {
    return html`<img class="picture" src=${this.frame} alt="" />`;
  }

  /** Read the stream at `url`, or none where it is `null`, dropping the
   *  frame of any other. */
  private follow(url: string | null): void {
    if (url === (this.reading?.url ?? null)) return;
    this.reading?.stop();
    this.show(null);
    this.reading =
      url === null
        ? null
        : watchPicture(
            url,
            (jpeg) => this.show(URL.createObjectURL(jpeg)),
            () => this.lost(),
          );
  }

  /** Draw `frame`, letting go of the one before it. */
  private show(frame: string | null): void {
    if (this.frame !== null) URL.revokeObjectURL(this.frame);
    this.frame = frame;
  }

  /** The camera app's route for the train held, `null` where the picture is
   *  not to be drawn. Track power does not matter: a train standing dark is
   *  still worth seeing. Controls taken out of the page still update, so
   *  they ask for nothing. */
  private get watched(): string | null {
    const cab = this.cab;
    if (
      !this.isConnected ||
      !this.current ||
      cab === null ||
      cab.holder !== this.throttle ||
      !cab.camera ||
      !this.railroad
    ) {
      return null;
    }
    return pictureUrl(this.railroad, cab.train, this.attempt);
  }

  /** The stream failed, ended or stalled: the thumbnail shows, and the
   *  picture is asked for again after `RETRY_MS`, while it is still wanted. */
  private lost(): void {
    this.failed = true;
    if (this.retry !== null) clearTimeout(this.retry);
    this.retry = setTimeout(() => {
      this.retry = null;
      this.attempt += 1;
      this.failed = false;
    }, RETRY_MS);
  }

  /** Stop watching: no retry pending, and the next picture starts afresh. */
  private unwatch(): void {
    if (this.retry !== null) clearTimeout(this.retry);
    this.retry = null;
    this.failed = false;
    this.attempt = 0;
  }

  /**
   * Where the train is and where it is going: *at* the block it stands in,
   * *next* the first block of the road ahead and *to* the last, the two
   * outlined as the run view outlines a block — solid where the lock is held,
   * dashed where the route is chosen or the block expected, the claim's word
   * in the block's `aria-label`. A train crossing a transit stands in no block,
   * and says so; with no road ahead, *next* and *to* read *—*.
   */
  private blocks(cab: Cab) {
    const next = cab.ahead[0];
    const to = cab.ahead.at(-1);
    const road = (label: string, block: Ahead | undefined) => html`
      <span class="label">${label}</span>
      ${block === undefined
        ? html`<span class=${`block ${label} none`}>—</span>`
        : html`<span
            class=${`block ${label} ${block.claim}`}
            aria-label=${`${block.block}, ${block.claim}`}
            >${block.block}</span
          >`}
    `;
    return html`<div class="blocks">
      ${cab.block === null
        ? html`<span class="label"></span
            ><span class="block at none">crossing a transit</span>`
        : html`<span class="label">at</span><span class="block at">${cab.block}</span>`}
      ${road("next", next)} ${road("to", to)}
    </div>`;
  }

  /**
   * The signal the train reads, as an SBB system L main signal over its
   * distant signal (ADR-0094, FDV R 300.2 figs 519, 524 and 528). Stop
   * lights the main red and leaves the distant dark, caution the main green
   * and both ambers (Warnung), clear the main green and both greens, and no
   * aspect lights nothing. It is the aspect at the end the reverser points
   * the train to: the end its facing names for Forward, the block's other end
   * for Reverse (ADR-0025). Like the clock it is a picture of a thing on the
   * railroad, so the heads and their lamps keep their colours in either
   * theme; the rims follow the page.
   */
  private signal(cab: Cab) {
    const aspect = this.reverse ? cab.tailAspect : cab.aspect;
    const lit = aspect === null ? [] : LIT[aspect];
    return html`<svg
      class="signal"
      viewBox="0 0 52 160"
      role="img"
      aria-label=${aspect === null ? "no signal ahead" : `signal ahead: ${aspect}`}
    >
      <rect class="mast" x="22" y="128" width="8" height="32" />
      <rect class="head main" x="7" y="4" width="38" height="68" rx="17" fill="#0d0f12" />
      <rect class="head distant" x="3" y="80" width="46" height="50" rx="5" fill="#0d0f12" />
      ${LAMPS.map(({ head, lamp, x, y, r }) =>
        lit.includes(`${head} ${lamp}`)
          ? svg`<circle class=${`lamp ${head} ${lamp} lit`} cx=${x} cy=${y} r=${r} fill=${COLOUR[lamp]} />`
          : svg`<circle class=${`lamp ${head} ${lamp}`} cx=${x} cy=${y} r=${r} fill="#22262d" />`,
      )}
    </svg>`;
  }

  /**
   * What a person can switch on this train, by the names the catalogue gives
   * them (ADR-0045), in the order the roster lists them, down the left column
   * and then down the right, the left taking the odd one (#1031), every one
   * of them: where they do not fit, they scroll and nothing else does. The
   * shunting button comes before them on every train (#1917), and a train
   * whose cars declare none shows it alone, which is most of the stock a
   * railroad owns.
   *
   * A latching one asks, at a press, for the opposite of what the button
   * shows. A momentary one asks for on as the pointer goes down and for off
   * as it comes up, is cancelled or is lost — the button captures it, so a
   * finger sliding off still ends the hold — and Space or Enter held on it
   * does the same, the key's repeat ignored
   * ([#981](https://github.com/rails49/control/issues/981)). A hold also
   * ends as the button loses focus, the page is hidden or the panel is
   * removed, and its end asks for off over dead rails too
   * ([#994](https://github.com/rails49/control/issues/994)). Either way the
   * button shows what `state/functions` says, `aria-pressed` where it is on
   * — it changes when `layout` says it switched it and not when it was
   * pressed ([#856](https://github.com/rails49/control/issues/856)). Live
   * whenever this throttle holds the train over live rails, granted move or
   * not, and otherwise drawn with their state and dead.
   */
  private functions(cab: Cab) {
    const buttons = [
      this.shunting(cab),
      ...(cab.joinRequest === null ? [] : [this.joined(cab.joinRequest)]),
      ...cab.functions.map((one) => this.function(cab, one)),
    ];
    const half = Math.ceil(buttons.length / 2);
    return html`<div class="functions">
      <div class="column">${buttons.slice(0, half)}</div>
      <div class="column">${buttons.slice(half)}</div>
    </div>`;
  }

  /** The shunting switch (GLOSSARY.md, Shunting, #1917), drawn as a
   *  latching function and no function: `aria-pressed` is what the train's
   *  row on `state/speeds` says, and a press sends a `throttle_wanted`. */
  private shunting(cab: Cab) {
    return html`
      <!-- // own control: the shunting switch -->
      <button
        class="function shunting"
        aria-pressed=${cab.shunting}
        ?disabled=${!this.shuntable(cab)}
        @click=${() => this.shunt(cab)}
      >
        Shunting
      </button>
    `;
  }

  /** "Joined", on a train whose join's last move is granted: a press says
   *  `joined-wanted` with the request's id, which the app sends as
   *  `arrival_wanted`. */
  private joined(id: string) {
    return html`
      <sl-button
        class="joined"
        ?disabled=${!this.live}
        @click=${() => this.live && this.say<string>("joined-wanted", id)}
      >
        Joined
      </sl-button>
    `;
  }

  private function(cab: Cab, one: CabFunction) {
    return one.mode === "momentary"
      ? this.heldButton({
          name: "function",
          label: one.name,
          pressed: one.on,
          disabled: !this.live,
          hold: () => this.holdFunction(cab.train, one.name),
          letGo: () => this.letting(cab.train, one.name),
        })
      : html`
          <!-- // own control: throttle function button, latching -->
          <button
            class="function"
            aria-pressed=${one.on}
            ?disabled=${!this.live}
            @click=${() => this.switching(cab.train, one.name, !one.on)}
          >
            ${one.name}
          </button>
        `;
  }

  /** A momentary function's button, held and not latched.
   *  `hold` is called as the pointer goes down on it or a hold key does, the
   *  key's repeat ignored. `letGo` is called at each end of the hold: the
   *  pointer up, cancelled or its capture lost, the key up, the focus lost.
   *  The button captures the pointer, so a finger sliding off still ends the
   *  hold. Several ends may come for one hold. */
  private heldButton(button: HeldButton) {
    const { name, label, pressed, disabled, hold, letGo } = button;
    const key = (act: (event: KeyboardEvent) => void) => (event: KeyboardEvent) => {
      if (!HOLD_KEYS.has(event.key)) return;
      event.preventDefault();
      act(event);
    };
    return html`
      <!-- // own control: a momentary function's button -->
      <button
        class=${name}
        aria-pressed=${pressed}
        ?disabled=${disabled}
        @pointerdown=${(event: PointerEvent) => {
          (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
          hold();
        }}
        @pointerup=${letGo}
        @pointercancel=${letGo}
        @lostpointercapture=${letGo}
        @keydown=${key((event) => {
          if (!event.repeat) hold();
        })}
        @keyup=${key(letGo)}
        @blur=${letGo}
      >
        ${label}
      </button>
    `;
  }

  /** The stop, at the bottom of the left column: the slider to 0 and the
   *  train's `0` at once. */
  private stop(cab: Cab) {
    return html`
      <!-- // own control: the stop -->
      <button
        class="stop"
        aria-label="Stop"
        ?disabled=${!this.live}
        @click=${() => this.drive(cab.train, 0, true)}
      >
        ${SQUARE}
      </button>
    `;
  }

  /**
   * The button under the slider (ui/THROTTLE.md): the reverser where the
   * train stands, the slider is at 0 and the brake is not held, and the brake,
   * held and not latched, everywhere else. The brake is held and let go of
   * as a momentary function's button is (`heldButton`). It is one button for
   * both, so the click that follows the brake's pointer coming up lands here
   * and flips nothing (`brakeClick`). A timer of 0, set as the pointer comes
   * up, is cancelled or loses its capture, clears `brakeClick` after that
   * click has had its turn. A press of the reverser flips it and sends
   * nothing.
   */
  private underSlider(cab: Cab) {
    const brake = this.braked !== null || this.slider > 0 || cab.speed !== 0;
    const way = this.reverse ? "Reverse" : "Forward";
    const letGo = () => this.unbraking();
    const pointerGone = () => {
      this.unbraking();
      setTimeout(() => (this.brakeClick = false));
    };
    const key = (act: (event: KeyboardEvent) => void) => (event: KeyboardEvent) => {
      this.brakeClick = false;
      if (!brake || !HOLD_KEYS.has(event.key)) return;
      event.preventDefault();
      act(event);
    };
    return html`
      <!-- // own control: the brake or the reverser -->
      <button
        class=${brake ? "brake" : "reverser"}
        aria-label=${brake ? "Brake" : `${way}: press for ${this.reverse ? "Forward" : "Reverse"}`}
        aria-pressed=${brake ? String(this.braked !== null) : nothing}
        ?disabled=${!this.live || (brake && cab.shunting)}
        @pointerdown=${(event: PointerEvent) => {
          this.brakeClick = brake;
          if (!brake) return;
          (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
          this.braking(cab);
        }}
        @pointerup=${pointerGone}
        @pointercancel=${pointerGone}
        @lostpointercapture=${pointerGone}
        @keydown=${key((event) => {
          if (!event.repeat) this.braking(cab);
        })}
        @keyup=${key(letGo)}
        @blur=${letGo}
        @click=${() => {
          const braked = this.brakeClick;
          this.brakeClick = false;
          if (!brake && !braked) this.flip();
        }}
      >
        ${brake ? BRAKE : this.reverse ? REVERSE : FORWARD}
      </button>
    `;
  }

  /**
   * The speed, the slider and the button under it (ui/THROTTLE.md).
   *
   * Nothing holds the slider or the train to the speed limit (#1661). A top
   * that falls below where the slider stands moves nothing and sends nothing:
   * `aria-valuenow` keeps the km/h last sent.
   */
  private driving(cab: Cab) {
    const way = this.reverse ? "Reverse" : "Forward";
    const { limit, maximum } = cab;
    const above = limit !== null && cab.speed > limit;
    return html`
      <div class=${above ? "reading above" : "reading"}>
        ${Math.round(cab.speed)}<span class="unit">km/h</span>
      </div>
      <div class="under">
        ${limit === null ? nothing : html`<span class="limit">limit ${Math.round(limit)}</span>`}
      </div>
      ${cab.assumed ? html`<div class="assumed">assumed</div>` : nothing}
      <div class="motion">${this.reverse ? REVERSE : FORWARD}<span>${way}</span></div>
      <!-- // own control: the throttle slider -->
      <div role="slider"
        class="track"
        tabindex=${this.live ? 0 : -1}
        aria-label="speed"
        aria-orientation="vertical"
        aria-valuemin="0"
        aria-valuemax=${String(cab.top)}
        aria-valuenow=${String(this.slider)}
        aria-valuetext=${`${this.slider} km/h ${way}`}
        aria-disabled=${String(!this.live)}
        style=${`--value: ${Math.min(1, this.slider / cab.top)}`}
        @pointerdown=${(event: PointerEvent) => this.grab(cab, event)}
        @pointermove=${(event: PointerEvent) => this.dragging(cab, event)}
        @pointerup=${() => (this.drag = null)}
        @pointercancel=${() => (this.drag = null)}
        @keydown=${(event: KeyboardEvent) => this.keyed(cab, event)}
      >
        <span class="fill"></span>
        ${limit === null
          ? nothing
          : html`<span
              class="limit-line"
              style=${`--limit: ${Math.min(1, limit / cab.top)}`}
            ></span>`}
        ${maximum === null
          ? nothing
          : html`<span
              class="maximum-mark"
              style=${`--maximum: ${Math.min(1, maximum / cab.top)}`}
            ></span>`}
        ${TICKS.map(
          (at) =>
            html`<b class=${(at / 20) * cab.top <= this.slider + 1e-9 ? "tick lit" : "tick"}
              style=${`--at: ${at}`}></b>`,
        )}
        <span class="thumb"><i></i><i></i><i></i></span>
      </div>
      ${this.underSlider(cab)}
    `;
  }

  // --- what goes on the bus -------------------------------------------------

  /** A pointer down on the track. On the thumb, the drag starts from where
   *  the thumb is drawn and nothing moves until the pointer does; anywhere
   *  else, the slider goes to the pointer first, 0 below its travel and the
   *  top speed above it, and the drag starts from there. */
  private grab(cab: Cab, event: PointerEvent): void {
    const track = this.track;
    if (!this.live || this.braked !== null || track === null) return;
    track.setPointerCapture?.(event.pointerId);
    const box = track.getBoundingClientRect();
    const span = box.height - 2 * TRACK_PAD_PX;
    if (span > 0 && !(event.target as Element).closest(".thumb")) {
      this.slide(cab, ((box.bottom - TRACK_PAD_PX - event.clientY) / span) * cab.top);
    }
    const from = Math.min(cab.top, this.slider);
    this.drag = { pointer: event.pointerId, y: event.clientY, from, span };
  }

  /** The pointer moved over the track: the slider to the km/h it was
   *  grabbed at, plus the distance the pointer went up over the track's
   *  usable height times the top speed as it now stands. A top that changes
   *  during the drag moves nothing until the pointer moves. */
  private dragging(cab: Cab, event: PointerEvent): void {
    const drag = this.drag;
    if (drag === null || drag.pointer !== event.pointerId || drag.span <= 0) return;
    this.slide(cab, drag.from + ((drag.y - event.clientY) / drag.span) * cab.top);
  }

  /** A key on the track: the arrows 1 km/h, PageUp and PageDown 10 km/h,
   *  and nothing while the brake is held. */
  private keyed(cab: Cab, event: KeyboardEvent): void {
    const by: Record<string, number> = {
      ArrowUp: STEP,
      ArrowRight: STEP,
      ArrowDown: -STEP,
      ArrowLeft: -STEP,
      PageUp: PAGE,
      PageDown: -PAGE,
    };
    const step = by[event.key];
    if (step === undefined) return;
    event.preventDefault();
    if (this.braked === null) this.slide(cab, this.slider + step);
  }

  /** Move the slider to `to` km/h, held to 0 and the top speed and rounded
   *  to the whole km/h, and drive the train there where that is a value it
   *  is not at already. */
  private slide(cab: Cab, to: number): void {
    const value = Math.round(Math.min(cab.top, Math.max(0, to)));
    if (value !== this.slider) this.drive(cab.train, value);
  }

  /** The reverser pressed: it changes way and sends nothing. */
  private flip(): void {
    if (this.live) this.reverse = !this.reverse;
  }

  /** The slider moved, or the stop pressed: one `throttle_wanted` carrying
   *  the number now shown, signed by the reverser. `atOnce` is the stop's;
   *  the slider never sends it. Neither frame carries `braking`. */
  private drive(train: string, speed: number, atOnce = false): void {
    if (!this.live) return;
    this.slider = speed;
    this.ask(train, atOnce ? { atOnce } : {});
  }

  /** One `throttle_wanted` with the slider's value, signed by the reverser,
   *  and `shunting` while the train's row says it shunts. */
  private ask(train: string, extras: ThrottleExtras): void {
    this.say<ThrottleWanted>("throttle-wanted", {
      train,
      speed: this.reverse && this.slider !== 0 ? -this.slider : this.slider,
      throttle: this.throttle,
      ...(this.cab?.shunting ? { shunting: true } : {}),
      ...extras,
    });
  }

  /** Whether shunting can be pressed: off at any speed, on only at or below
   *  the shunting speed, and never on a join's last move, where `layout`
   *  holds the train in shunting. */
  private shuntable(cab: Cab): boolean {
    return (
      this.live &&
      cab.joinRequest === null &&
      (cab.shunting || cab.shuntingSpeed === null || cab.speed <= cab.shuntingSpeed)
    );
  }

  /** Shunting pressed: one `throttle_wanted` asking for the opposite of what
   *  the train's row says. Asking for it holds the slider to the shunting
   *  speed. A brake held stays held until the row says the train shunts. */
  private shunt(cab: Cab): void {
    if (!this.shuntable(cab)) return;
    const shunting = !cab.shunting;
    if (shunting && cab.shuntingSpeed !== null) {
      this.slider = Math.min(this.slider, cab.shuntingSpeed);
    }
    this.ask(cab.train, this.braked !== null ? { braking: true, shunting } : { shunting });
  }

  /** The brake held: a drag of the slider ends, the slider goes down to the
   *  train's speed, and one frame with `braking` true carries it. The hold is
   *  remembered so that only its end sends the false. */
  private braking(cab: Cab): void {
    if (!this.live || cab.shunting || this.braked !== null) return;
    this.braked = cab.train;
    this.drag = null;
    this.slowed(cab);
    this.ask(cab.train, { braking: true });
    this.sayHolding();
  }

  /** The slider down to the train's speed in whole km/h, where that is
   *  lower than where it stands, sending nothing. */
  private slowed(cab: Cab): void {
    this.slider = Math.min(this.slider, Math.round(cab.speed));
  }

  /** The brake let go of: one frame with `braking` false, once for each hold
   *  however many of its ends arrive. Unguarded, as `letting` is. */
  private unbraking(): void {
    const train = this.braked;
    if (train === null) return;
    this.braked = null;
    this.ask(train, { braking: false });
    this.sayHolding();
  }

  /** A function pressed: one `function_wanted` asking for the opposite of
   *  what the button shows. The button waits for `state/functions`. */
  private switching(train: string, name: string, on: boolean): void {
    if (!this.live || this.cab?.train !== train) return;
    this.say<FunctionWanted>("function-wanted", {
      train,
      throttle: this.throttle,
      function: name,
      on,
    });
  }

  /** A momentary function's button held: one `function_wanted` for on, and
   *  the hold remembered so that only its end asks for off. */
  private holdFunction(train: string, name: string): void {
    if (!this.live || this.cab?.train !== train || this.held.has(name)) return;
    this.held.set(name, train);
    this.switching(train, name, true);
    this.sayHolding();
  }

  /** A momentary function's button let go of: one `function_wanted` for off,
   *  once for each hold however many of its ends arrive — a pointer up is
   *  followed by the capture's loss, a blur by the key coming up. Unguarded,
   *  where the start is guarded: over dead rails, or for a train this
   *  throttle no longer holds, the off still goes, and `layout` takes it at
   *  any power and drops it where the train is not this throttle's (#994). */
  private letting(train: string, name: string): void {
    if (this.held.get(name) !== train) return;
    this.held.delete(name);
    this.say<FunctionWanted>("function-wanted", {
      train,
      throttle: this.throttle,
      function: name,
      on: false,
    });
    this.sayHolding();
  }

  /** Every hold on the panel let go of, the brake's too, as `letting` lets
   *  go of one. */
  private lettingAll(): void {
    this.unbraking();
    this.lettingFunctions();
  }

  private lettingFunctions(): void {
    for (const [name, train] of [...this.held]) this.letting(train, name);
  }

  /** A forced stop lets go of what a hand had hold of. The brake ends with no
   *  frame, and the slider stays where it is. */
  private letGoAtForcedStop(): void {
    this.braked = null;
    this.drag = null;
    this.lettingFunctions();
    this.sayHolding();
  }

  /** Say `holding-changed`: whether the brake or a momentary function's
   *  button is held. */
  private sayHolding(): void {
    this.say<boolean>("holding-changed", this.braked !== null || this.held.size > 0);
  }

  /** An event for the page. A panel being removed is out of the page
   *  already, so what it says then is said from the root it was drawn in. */
  private say<T>(name: string, detail: T): void {
    const from = this.isConnected ? this : this.home;
    from?.dispatchEvent(
      new CustomEvent<T>(name, { detail, bubbles: true, composed: true }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-driving": TcDriving;
  }
}
