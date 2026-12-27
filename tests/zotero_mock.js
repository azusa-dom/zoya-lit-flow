// Runs a generated 02_zotero_update.js against an in-memory stand-in for the Zotero API.
// Usage: node zotero_mock.js 02_zotero_update.js library.json [apply]
const fs = require("fs");
const [script, library, apply] = process.argv.slice(2);
const { items, collections } = JSON.parse(fs.readFileSync(library, "utf8"));

const byId = new Map(collections.map(c => [c.id, c]));
const all = new Map();
class Item {
  constructor(data) { Object.assign(this, { deleted: false, tags: [], pdfs: [], ...data }); }
  getField(name) { return this[name] || ""; }
  setField(name, value) { this[name] = value; }
  getNotes() { return Array(this.notes).fill(0); }
  getAttachments() { return this.pdfs.map((_, i) => `${this.key}/${i}`); }
  getCollections() { return this.collections; }
  addToCollection(id) { this.collections.push(id); }
  removeFromCollection(id) { this.collections = this.collections.filter(c => c !== id); }
  hasTag(tag) { return this.tags.includes(tag); }
  addTag(tag) { this.tags.push(tag); }
  isRegularItem() { return true; }
  async saveTx() { this.saved = true; }
}
for (const data of items) all.set(data.key, new Item(data));

const Zotero = {
  Libraries: { userLibraryID: 1 },
  Collections: { getByLibrary: () => [...byId.values()] },
  Collection: class {
    constructor(data) { Object.assign(this, data); }
    async saveTx() { this.id = byId.size + 1; byId.set(this.id, this); }
  },
  Items: {
    getByLibraryAndKeyAsync: async (_, key) => all.get(key) || false,
    getAll: async () => [...all.values()].filter(i => !i.deleted),
    getAsync: async id => {
      const [key, i] = id.split("/");
      const { path, annotations } = all.get(key).pdfs[i];
      return { isPDFAttachment: () => true, attachmentPath: path, getAnnotations: () => Array(annotations).fill(0) };
    },
  },
  Attachments: {
    importFromFile: async ({ file, parentItemID }) => {
      const parent = [...all.values()].find(i => i.id === parentItemID);
      parent.pdfs.push({ path: file, annotations: 0 });
    },
  },
  RecognizeDocument: { autoRecognizeItems: async () => {} },
};

let code = fs.readFileSync(script, "utf8");
if (apply) code = code.replace("const DRY_RUN = true;", "const DRY_RUN = false;");
const AsyncFunction = (async () => {}).constructor;
new AsyncFunction("Zotero", code)(Zotero).then(out => {
  console.log(JSON.stringify({ result: JSON.parse(out), items: Object.fromEntries(all) }));
});
