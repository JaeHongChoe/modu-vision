const assert=require('node:assert/strict');
const fs=require('node:fs');const Module=require('node:module');const path=require('node:path');const test=require('node:test');const ts=require('typescript');
const scopeFile=path.resolve(__dirname,'../src/renderer/components/training/scopedTrainingJob.ts');
const scopeModule=new Module(scopeFile,module);scopeModule.filename=scopeFile;scopeModule.paths=Module._nodeModulePaths(path.dirname(scopeFile));
scopeModule._compile(ts.transpileModule(fs.readFileSync(scopeFile,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,scopeFile);
const {scopedTrainingJob}=scopeModule.exports;
test('completed jobs cannot fire a new project or labelset callback before reset effects',()=>{
  const job={status:'completed',task:'classification',source_dataset_path:'/same/source',training_provenance:{labelset_id:'labels-v1'}};
  const snapshot={scope:'projectA',job};
  assert.equal(scopedTrainingJob(snapshot,'projectA','/same/source','labels-v1','classification'),job);
  assert.equal(scopedTrainingJob(snapshot,'projectB','/same/source','labels-v1','classification'),null);
  assert.equal(scopedTrainingJob(snapshot,'projectA','/new/source','labels-v1','classification'),null);
  assert.equal(scopedTrainingJob(snapshot,'projectA','/same/source','labels-v2','classification'),null);
  assert.equal(scopedTrainingJob(snapshot,'projectA','/same/source','labels-v1','segmentation'),null);
});
