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

function problem(text) {
  if (typeof text !== "string" || text.length === 0) return null;
  if (LITERAL.test(text) || ARBITRARY.test(text) || PALETTE.test(text)) return MESSAGE;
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
    const script = {
      Literal: (node) => check(node, node.value),
      TemplateElement: (node) => check(node, node.value.cooked ?? node.value.raw),
    };
    const services = context.sourceCode.parserServices;
    if (services?.defineTemplateBodyVisitor) {
      return services.defineTemplateBodyVisitor(
        { VLiteral: (node) => check(node, node.value), ...script },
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
        const words = value.toLowerCase().match(/[a-z]+/g) ?? [];
        if (problem(value) || words.some((w) => NAMED.has(w))) context.report({ node, message: MESSAGE });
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
