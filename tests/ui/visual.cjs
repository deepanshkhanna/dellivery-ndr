"use strict";
// Compatibility entry point; all executable browser suites now target v2.
const {spawnSync}=require("node:child_process");
const path=require("node:path");
for(const name of ["desk-v2-browser.cjs","desk-v2-adverse.cjs","customer-v2-browser.cjs","motion-v2.browser.cjs"]){
  const run=spawnSync(process.execPath,[path.join(__dirname,name)],{stdio:"inherit",windowsHide:true});
  if(run.error) throw run.error;
  if(run.status!==0) process.exit(run.status??1);
}
