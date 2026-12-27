// Local ESLint rules: colours come only from the tokens of fe/src/styles/tokens.css (as Tailwind classes such
// as `bg-surface` or `text-accent`, or as var(--token)). Any colour value written here fails the lint.
import { colourTokens } from "../tokens.config.js";

const TOKENS = new Set(colourTokens());

// Colour literals: #rgb, #rrggbb(aa), and the CSS colour functions.
const LITERAL = /(^|[^\w&])#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})(?![\w-])|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\(/i;
// Tailwind arbitrary colours, e.g. bg-[#fff], text-[rgb(1,2,3)], border-[color:var(--x)], fill-[red].
const ARBITRARY = /\b[a-z-]+-\[(?:#|(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb|color)\(|color:)/i;
// Tailwind's default palette, e.g. bg-red-500, text-slate-50/50. The palette is off, so these do nothing.
const PALETTE =
  /\b(?:bg|text|border(?:-[trblxyse])?|ring|ring-offset|outline|fill|stroke|from|via|to|decoration|divide|placeholder|caret|accent|shadow|inset-shadow|inset-ring|drop-shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|taupe|mauve|mist|olive)-(?:50|[1-9]00|950)\b|\b(?:bg|text|border|ring|fill|stroke|outline|from|via|to|divide)-(?:white|black)\b/;
// var(--name) that is not a colour token, used in a colour position: e.g. bg-[var(--made-up)].
const ARBITRARY_VAR = /\b(?:bg|text|border|ring|outline|fill|stroke|from|via|to|decoration|divide|caret|accent)-\[var\(--([\w-]+)\)\]/g;

// CSS named colours (only checked in CSS declarations, where a word in a value is a colour).
const NAMED = new Set(
  (
    "aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood " +
    "cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray " +
    "darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen " +
    "darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue " +
    "firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew " +
    "hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan " +
    "lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray " +
    "lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue " +
    "mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred " +
    "midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid " +
    "palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple " +
    "rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue " +
    "slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white " +
    "whitesmoke yellow yellowgreen"
  ).split(" "),
);

const MESSAGE = "Colour value outside the design tokens: use a token class (e.g. bg-surface) or var(--token).";

// Tailwind arbitrary values holding a word, e.g. bg-[red] or text-[color:navy]: a named colour there is a colour.
const ARBITRARY_WORD = /\b[a-z-]+-\[(?:[a-z-]+:)?([a-z]+)\]/gi;
// Style properties whose value is a colour (camelCase or kebab-case), e.g. :style="{ color: 'red' }".
const COLOUR_PROPERTY = /^(?:color|background|background-?color|border(?:-?(?:top|right|bottom|left|inline|block))?(?:-?color)?|outline(?:-?color)?|fill|stroke|caret-?color|accent-?color|text-?decoration-?color|column-?rule-?color|box-?shadow|text-?shadow)$/i;

const COLOUR_ATTRIBUTE = new Set(["fill", "stroke", "color", "stop-color", "flood-color", "lighting-color", "bgcolor"]);

/** True when a value names a CSS colour word once token references such as var(--id-blue) are removed. */
function hasNamedColour(value) {
  const words = value.replace(/var\(\s*--[\w-]+\s*\)/g, " ").toLowerCase().match(/[a-z]+/g) ?? [];
  return words.some((w) => NAMED.has(w));
}

function problem(text) {
  if (typeof text !== "string" || text.length === 0) return null;
  if (LITERAL.test(text) || ARBITRARY.test(text) || PALETTE.test(text)) return MESSAGE;
  for (const m of text.matchAll(ARBITRARY_WORD)) {
    if (NAMED.has(m[1].toLowerCase())) return MESSAGE;
  }
  for (const m of text.matchAll(ARBITRARY_VAR)) {
    if (!TOKENS.has(m[1])) return `'--${m[1]}' is not a colour token of fe/src/styles/tokens.css.`;
  }
  return null;
}

const noColourValues = {
  meta: {
    type: "problem",
    docs: { description: "Colours only from fe/src/styles/tokens.css" },
    schema: [],
  },
  create(context) {
    const check = (node, text) => {
      const message = problem(text);
      if (message) context.report({ node, message });
    };
    const keyName = (key) => (key?.type === "Identifier" ? key.name : typeof key?.value === "string" ? key.value : "");
    const script = {
      Literal: (node) => check(node, node.value),
      // A named colour as the value of a colour property: { color: "red" }, { backgroundColor: `navy` }.
      Property: (node) => {
        if (!COLOUR_PROPERTY.test(keyName(node.key))) return;
        const v = node.value;
        const text = v.type === "Literal" ? v.value : v.type === "TemplateLiteral" ? v.quasis.map((q) => q.value.raw).join(" ") : null;
        if (typeof text === "string" && hasNamedColour(text)) context.report({ node: v, message: MESSAGE });
      },
      TemplateElement: (node) => check(node, node.value.cooked ?? node.value.raw),
    };
    const services = context.sourceCode.parserServices;
    if (services?.defineTemplateBodyVisitor) {
      return services.defineTemplateBodyVisitor(
        {
          VLiteral: (node) => check(node, node.value),
          // Static colour attributes: style="color: red", fill="blue", stroke, stop-color and similar.
          VAttribute: (node) => {
            if (node.directive || !node.value) return;
            const name = node.key.name.toLowerCase();
            const value = node.value.value;
            const bad =
              name === "style"
                ? value.split(";").some((decl) => {
                    const [prop, ...rest] = decl.split(":");
                    return COLOUR_PROPERTY.test((prop ?? "").trim()) && hasNamedColour(rest.join(":"));
                  })
                : COLOUR_ATTRIBUTE.has(name) && hasNamedColour(value);
            if (bad) context.report({ node, message: MESSAGE });
          },
          ...script,
        },
        script,
      );
    }
    return script;
  },
};

// The same rule for CSS files (with @eslint/css). Custom properties defined here would bypass the tokens.
const noCssColourValues = {
  meta: {
    type: "problem",
    docs: { description: "Colours only from fe/src/styles/tokens.css, in CSS" },
    schema: [],
  },
  create(context) {
    return {
      Declaration(node) {
        const value = context.sourceCode.getText(node.value);
        if (node.property.startsWith("--")) {
          context.report({ node, message: "Define colour tokens in fe/src/styles/tokens.css, not here." });
          return;
        }
        if (problem(value) || hasNamedColour(value)) context.report({ node, message: MESSAGE });
        for (const m of value.matchAll(/var\(--([\w-]+)/g)) {
          if (!TOKENS.has(m[1]) && /color|background|border|fill|stroke|outline|shadow/.test(node.property)) {
            context.report({ node, message: `'--${m[1]}' is not a colour token of fe/src/styles/tokens.css.` });
          }
        }
      },
    };
  },
};

export default {
  meta: { name: "support-local" },
  rules: { "no-colour-values": noColourValues, "no-css-colour-values": noCssColourValues },
};
