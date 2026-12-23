import {watchSessions} from './monitor-view/sync.mjs';
import {startBridge} from './monitor-view/bridge.mjs';
import {DatabaseSync} from 'node:sqlite';
import {join} from 'node:path';
import {home,activate} from './dsh-session.mjs';
import {installAutomation} from './dsh-automation.mjs';

export function apply(ctx){
  if(!ctx.get('sessionController')){
    ctx.provide('sessionController',{
      monitorSdk:true,
      async create({sessionId,cwd,agentPreset}){
        if(!/^session-[a-zA-Z0-9_-]{1,128}$/.test(sessionId)||!cwd)throw Error('Invalid reserved session');
        const agent=await activate(ctx,{reserved:sessionId,cwd,agent:agentPreset});
        if(agent.session.id!==sessionId || !await ctx.get('sessions').flush(agent.session))
          throw Error('Could not persist reserved session');
        return {sessionId};
      },
      async resolveAgent(sid){return {agent:await activate(ctx,{session:sid})}},
    });
  }
  const hooks=installAutomation(ctx,'sdk');
  const exit=ctx.get('appExit');
  const hold=setInterval(()=>{},60000);
  ctx.effect(()=>()=>clearInterval(hold));
  async function start(){
    await watchSessions(ctx,'sdk');
    await ctx.get('loader').await();
    await hooks.sync();
    const db=new DatabaseSync(join(home,'automation.sqlite'),{readOnly:true});
    const check=setInterval(()=>{
      try{
        if(db.prepare("SELECT 1 FROM metadata WHERE key='rollback'").get())exit(0);
      }catch{}
    },3000);
    ctx.effect(()=>()=>{clearInterval(check);db.close()});
    await startBridge(ctx,'sdk');
  }
  void start().catch(e=>{console.error(String(e));exit(1)});
}
