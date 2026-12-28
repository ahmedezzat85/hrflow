// Local ESLint rules: text sizes, corners and fonts come only from look.config.js (LOOK-1), as classes such as `text-sm`
// and `rounded-lg`, so that every screen looks like HRFlow. A size written on a screen fails the lint.
import { CORNERS, FONTS, TEXT } from "../look.config.js";

const MESSAGE = "Text size, corner or font outside the shared set: use a name from look.config.js, or a shared part of src/styles/main.css.";

// Any value in brackets, or a variable: text-[13px], text-(length:--x), rounded-[6px], rounded-t-(--x), font-[Arial],
// [font-size:13px]. text-[...] and text-(...) may also hold a colour; colours have token classes, so none is needed.
const ARBITRARY = /(?:^|[\s:!])-?(?:text|rounded(?:-[a-z]{1,2})?|font)-[[(]|\[(?:font|font-size|font-family|border(?:-[a-z]+)*-radius):/;
// Tailwind's own names that look.config.js does not have: text-3xl, rounded-2xl, font-mono.
const SIZES = /^(?:xs|sm|md|base|lg|xl|\dxl)$/;
const CORNER_SIDES = /^(?:t|r|b|l|s|e|tl|tr|bl|br|ss|se|es|ee)$/;
const CORNER_NAMES = /^(?:xs|sm|md|lg|xl|\dxl|full|none|DEFAULT)$/;
// Text of these attributes is never a class: title="rounded-rectangle", data-testid="text-3xl".
const NOT_STYLE = /^(?:data-|aria-|(?:id|name|title|alt|placeholder|value|href|to|role|for|type)$)/;
const FAMILIES = new Set(["sans", "serif", "mono"]);
const STYLE_PROPERTY = /^(?:font|font-?size|font-?family|border(?:-?(?:top|bottom|start|end))?(?:-?(?:left|right|start|end))?-?radius)$/i;

function badName(word) {
  const name = word.split(":").pop().replace(/^!|!$/g, "").split("/")[0];
  if (name.startsWith("text-")) {
    const size = name.slice(5);
    return SIZES.test(size) && !(size in TEXT);
  }
  if (name.startsWith("rounded-")) {
    const parts = name.slice(8).split("-");
    if (CORNER_SIDES.test(parts[0])) parts.shift();
    const corner = parts.join("-") || "DEFAULT";
    return CORNER_NAMES.test(corner) && !(corner in CORNERS);
  }
  return name.startsWith("font-") && FAMILIES.has(name.slice(5)) && !(name.slice(5) in FONTS);
}

// Style text anywhere: "font-size: 9px", also for cssText and setAttribute.
const DECLARATION = /(?:^|[;{\s])(?:font-size|font-family|border(?:-[a-z]+)*-radius)\s*:/i;

// The short form, known by the size in it: "9px Arial", "font: 9px Arial".
const FONT_VALUE = /(?:^|\s)[\d.]+(?:px|r?em|pt|%|v[wh])(?:\/|\s)/;
const FONT_DECLARATION = /(?:^|[;{\s])font\s*:[^;]*?[\d.]+(?:px|r?em|pt|%|v[wh])/i;

function problem(text) {
  return typeof text === "string" && (ARBITRARY.test(text) || DECLARATION.test(text) || FONT_DECLARATION.test(text) || text.split(/\s+/).some(badName));
}

const declares = (text) => typeof text === "string" && text.split(";").some((d) => d.includes(":") && STYLE_PROPERTY.test(d.split(":")[0].trim()));

/** The name of the attribute a template node is in (`:style` and `style` are both "style"), or "". */
function attributeOf(node) {
  for (let at = node.parent; at; at = at.parent) {
    if (at.type !== "VAttribute") continue;
    return String((at.directive ? at.key.argument?.name ?? "" : at.key.name) ?? "").toLowerCase();
  }
  return "";
}

const keyOf = (node) => (node.type === "Identifier" ? node.name : node.value);
const valueOf = (node) => (node.type === "TemplateLiteral" ? node.quasis.map((q) => q.value.raw).join("0") : String(node.value ?? ""));
/** `el.style` or a variable named `style`. */
const isStyle = (node) => (node?.type === "MemberExpression" ? keyOf(node.property) === "style" : node?.type === "Identifier" && node.name === "style");

const noOwnSizes = {
  meta: { type: "problem", docs: { description: "Text sizes, corners and fonts only from look.config.js" }, schema: [] },
  create(context) {
    const report = (node) => context.report({ node, message: MESSAGE });
    const check = (node, text) => {
      const attribute = attributeOf(node);
      if (NOT_STYLE.test(attribute)) return;
      if (problem(text) || (attribute === "style" && declares(text))) report(node);
    };
    const script = {
      Literal: (node) => check(node, node.value),
      TemplateElement: (node) => check(node, node.value.cooked ?? node.value.raw),
      Property: (node) => {
        const key = keyOf(node.key);
        // `font` alone is also an ordinary word, so it counts only inside :style or with a size.
        if (typeof key === "string" && STYLE_PROPERTY.test(key) && (key !== "font" || attributeOf(node) === "style" || FONT_VALUE.test(valueOf(node.value)))) report(node);
      },
      AssignmentExpression: ({ left }) => {
        if (left.type === "MemberExpression" && isStyle(left.object) && STYLE_PROPERTY.test(String(keyOf(left.property)))) report(left);
      },
      CallExpression: (node) => {
        const { callee, arguments: [name] } = node;
        if (callee.type === "MemberExpression" && keyOf(callee.property) === "setProperty" && isStyle(callee.object)
          && name?.type === "Literal" && STYLE_PROPERTY.test(String(name.value))) report(node);
      },
    };
    const services = context.sourceCode.parserServices;
    if (!services?.defineTemplateBodyVisitor) return script;
    return services.defineTemplateBodyVisitor(
      {
        VLiteral: (node) => check(node, node.value),
        VAttribute: (node) => {
          if (node.directive || !node.value || node.key.name.toLowerCase() !== "style") return;
          if (declares(node.value.value) && !problem(node.value.value)) report(node); // the others: VLiteral
        },
        ...script,
      },
      script,
    );
  },
};

// The same for CSS files. @font-face is where the fonts themselves are named.
const noCssOwnSizes = {
  meta: { type: "problem", docs: { description: "Text sizes, corners and fonts only from look.config.js, in CSS" }, schema: [] },
  create(context) {
    let inFontFace = false;
    return {
      Atrule(node) {
        if (node.name === "font-face") inFontFace = true;
        if (node.name === "apply" && node.prelude && problem(context.sourceCode.getText(node.prelude))) {
          context.report({ node, message: MESSAGE });
        }
      },
      "Atrule:exit"(node) {
        if (node.name === "font-face") inFontFace = false;
      },
      Declaration(node) {
        if (!inFontFace && STYLE_PROPERTY.test(node.property)) context.report({ node, message: MESSAGE });
      },
    };
  },
};

export default { "no-own-sizes": noOwnSizes, "no-css-own-sizes": noCssOwnSizes };
