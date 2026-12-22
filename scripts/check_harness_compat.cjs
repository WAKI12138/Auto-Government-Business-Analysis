/** Offline compatibility check using the installed Harness runtime, without a profile or model call.
 * Run with Harness's Electron executable in ELECTRON_RUN_AS_NODE=1 mode:
 *   <Harness.exe> scripts/check_harness_compat.cjs <resources/app.asar/dsh>
 */
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const host = process.argv[2];
const repo = process.argv[3] || path.resolve(__dirname, '..');
if (!host) { console.error('Usage: check_harness_compat.cjs <Harness resources/app.asar/dsh> [repo]'); process.exit(2); }
const req = createRequire(path.join(path.resolve(host), 'package.json'));
const yaml = req('yaml');
const boot = req('@deepseek-ai/dsh-app-boot');
const manifest = JSON.parse(fs.readFileSync(path.join(repo, 'distribution/gov-pipeline/package.json'), 'utf8'));
const patch = path.join(repo, 'distribution/gov-pipeline/cordis.patch.yml');
const doc = yaml.parseDocument(fs.readFileSync(patch, 'utf8'), {
 customTags: [{ tag: 'tag:yaml.org,2002:js', resolve: value => value }],
});
const errors = doc.errors.map(e => e.message);
const compatibility = boot.evaluatePluginCompatibility(manifest);
if (compatibility) errors.push('Host version rejected: ' + JSON.stringify(compatibility));
const checked = [];
function inspect(entries) {
 for (const row of entries) {
  if (row.name === 'cordis:group') { inspect(row.config || []); continue; }
  try {
   req.resolve(row.name);
   const mod = req(row.name);
   const plugin = mod.default || mod;
   const schema = plugin.Config || mod.Config;
   if (schema) {
    schema(row.config || {});
    if (schema.type === 'object' && schema.dict) {
     const extra = Object.keys(row.config || {}).filter(k => !Object.hasOwn(schema.dict, k));
     if (extra.length) throw Error('Unsupported config fields: ' + extra.join(', '));
    }
   }
   checked.push(row.name);
  } catch (e) { errors.push(row.name + ': ' + e.message); }
  if (row.name === '@deepseek-ai/dsh-agent-preset') inspect(row.config.plugins || []);
 }
}
for (const op of doc.toJS() || []) if (op.insert) inspect(op.insert);
const expected = ['governance-pipeline','responsibility-decomposition','digital-support-analysis','swimlane-generation','workflow-evidence-research'];
for (const skill of expected) {
 const canonical = path.join(repo,'pipeline/skills',skill,'SKILL.md');
 const published = path.join(repo,'distribution/gov-pipeline/skills',skill,'SKILL.md');
 try {
  if (!fs.readFileSync(canonical).equals(fs.readFileSync(published))) errors.push('Skill differs: '+skill);
 } catch(e) { errors.push(e.message); }
}
console.log(JSON.stringify({status:errors.length?'failed':'passed',hostVersion:boot.getDshRuntimeVersion(),checkedModuleCount:checked.length,checkedModules:checked,skillCount:expected.length,errors,runtimeVerification:'offline module resolution and configuration schemas only; new Harness session still required'},null,2));
process.exitCode = errors.length ? 1 : 0;
