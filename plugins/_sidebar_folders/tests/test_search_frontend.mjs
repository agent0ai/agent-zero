import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

function setup() {
  const pending = [], selected = [], errors = [], apiCalls = [], viewport = {width: 412, height: 915};
  let savedConfig = {};
  const contexts = [{id:'parent',name:'Parent',project:{name:'project'}}, {id:'child',parent_context_id:'parent'}, {id:'other',name:'Other'}];
  const task = {id:'task',task_name:'Daily report'};
  const source = readFileSync(new URL('../webui/sidebar-folders-store.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export const store', 'const store');
  const chats = {contexts,displayName:row=>row.name || row.id,selectChat:id=>selected.push(['chat',id])};
  const tasks = {tasks:[task],selectTask:id=>selected.push(['task',id])};
  const store = vm.runInNewContext(`${source}\nstore`, {
    createStore:(_,value)=>value,
    callJsonApi:(url,data)=>{
      apiCalls.push([url,data]);
      if (url.endsWith('/search')) return new Promise((resolve,reject)=>pending.push({resolve,reject,data}));
      if (url === 'plugins' && data?.action === 'get_config') return Promise.resolve({ok:true,data:savedConfig});
      if (url === 'plugins' && data?.action === 'save_config') { savedConfig = {...data.settings}; return Promise.resolve({ok:true}); }
      return Promise.resolve({ok:true});
    },
    toastFrontendNotice:(_type,message)=>errors.push(message), chats, tasks,
    sidebar:{unregisterRowListExtension(){},rowMenuClose(){}}, projects:{projectList:[{name:'project',title:'Project'}]},
    pins:{isPinned:()=>false,isProjectPinned:()=>false,sortItems:(_,rows)=>rows},
    document:{activeElement:null,querySelector:()=>null},clearTimeout,console,
    window:{get innerWidth(){return viewport.width},get innerHeight(){return viewport.height}},
    Alpine:{nextTick:callback=>callback()},
  });
  chats.topLevelContexts=()=>store.sortRows('chat',contexts.filter(row=>!row.parent_context_id));
  tasks.visibleTasks=()=>store.sortRows('task',tasks.tasks);
  return {store,pending,selected,errors,apiCalls,contexts,task,viewport,setSavedConfig:cfg=>{savedConfig=cfg;}};
}

test('one query matches chat descendants and task logs without filtering Welcome sections',async()=>{
  const {store,pending,contexts,task,selected}=setup();
  const original=store.sections('chat');
  store.searchQuery='needle';const request=store.search();
  pending[0].resolve({matches:[{id:'child',title:true,parts:[{text:'needle child',match:true}]},{id:'task',title:false,parts:[{text:'needle output',match:true}]}]});await request;
  assert.equal(store.sections('chat',null,true)[0].rows[0].id,'parent');
  assert.equal(store.sections('task',null,true)[0].rows[0].id,'task');
  assert.equal(store.sections('chat',original),original);
  assert.equal(store.isOpen('chat','project'),false,'search does not save folder expansion');
  store.openSearchMatch(contexts[0],'chat');store.openSearchMatch(task,'task');
  assert.deepEqual(selected,[['chat','child'],['task','task']]);
  store.config.folder_view=false;
  assert.equal(store.sections('chat',null,true)[0].pinned,true,'flat search results use the shared rows without folder headings');
  store.config.project_filter='missing';
  assert.equal(store.sections('chat',null,true).length,0,'existing filters still apply');
});

test('stale queries, clearing, and unmounting cannot restore old search matches',async()=>{
  const {store,pending}=setup();
  store.searchQuery='old';const old=store.search();
  store.searchQuery='new';const current=store.search();
  pending[1].resolve({matches:[{id:'other',title:false,parts:[{text:'new',match:true}]}]});await current;
  pending[0].resolve({matches:[{id:'parent',title:false,parts:[{text:'old',match:true}]}]});await old;
  assert.equal(store.searchResults.other.parts[0].text,'new');
  store.searchQuery='typing';assert.equal(store.searchMatch({id:'other'},'chat'),null,'typing hides stale excerpts before debounce');
  const late=store.search();store.clearSearch();
  pending[2].resolve({matches:[{id:'parent',title:false,parts:[{text:'late',match:true}]}]});await late;
  assert.equal(Object.keys(store.searchResults).length,0);
  assert.equal(store.searchPending,false);
  store.searchQuery='unmounted';const unmounted=store.search();store.unmountList('chat');
  pending[3].resolve({matches:[{id:'parent',title:false,parts:[{text:'late',match:true}]}]});await unmounted;
  assert.equal(store.searchActive,false);
  assert.equal(Object.keys(store.searchResults).length,0);
});

test('No search clears results and late failures cannot disturb a newer query',async()=>{
  const {store,pending,errors}=setup();
  store.searchQuery='old';const old=store.search();store.searchQuery='new';
  pending[0].reject(new Error('old failure'));await old;
  assert.equal(errors.length,0);
  await store.setConfig({search_mode:'none'});
  assert.equal(store.searchQuery,'');assert.equal(store.searchActive,false);
  await store.search();assert.equal(pending.length,1,'hidden search never requests data');
});

test('empty list copy names search results only while a search is active',async()=>{
  const {store,pending}=setup();
  assert.equal(store.emptyMessage('task'),'No tasks to list.','an unfiltered empty list keeps the section wording');
  assert.equal(store.emptyMessage('chat'),'No chats to list.');
  store.searchQuery='needle';const request=store.search();
  assert.equal(store.emptyMessage('task'),'Searching…','a pending query reports progress');
  pending[0].resolve({matches:[]});await request;
  assert.equal(store.emptyMessage('task'),'No matching tasks.','only an active search talks about matches');
  assert.equal(store.emptyMessage('chat'),'No matching chats.');
  store.clearSearch();
  assert.equal(store.emptyMessage('task'),'No tasks to list.','clearing the search restores the section wording');
  const list = readFileSync(new URL('../webui/folder-list.html', import.meta.url), 'utf8');
  assert.ok(list.includes('emptyMessage(kind)'), 'the folder list renders the shared copy');
  assert.ok(!list.includes('No matching'), 'the folder list hardcodes no search wording');
});

test('a keyboard height change keeps the open search popover while a width change dismisses it',async()=>{
  const {store,viewport}=setup();
  const trigger={getBoundingClientRect:()=>({right:200,bottom:100})};
  store.openMenu('search',trigger);
  assert.equal(store.menu,'search');
  viewport.height=520;
  store.menuResize();
  assert.equal(store.menu,'search','a phone keyboard shrinking the height keeps the popover');
  viewport.width=800;
  store.menuResize();
  assert.equal(store.menu,'','a width change such as rotation still dismisses it');
  store.openMenu('folder',trigger);
  viewport.height=520;
  store.menuResize();
  assert.equal(store.menu,'','other menus keep dismissing on any resize');
});

test('Archived in search option defaults to Exclude, persists, and sits immediately before Search', async () => {
  const { store, setSavedConfig } = setup();
  assert.equal(store.config.search_include_archived, false, 'search_include_archived defaults to false');
  setSavedConfig({ search_include_archived: true });
  await store.loadConfig();
  assert.equal(store.config.search_include_archived, true, 'loadConfig reads boolean true');
  setSavedConfig({ search_include_archived: 'yes' });
  await store.loadConfig();
  assert.equal(store.config.search_include_archived, false, 'invalid values fall back to false');
  await store.setConfig({ search_include_archived: true });
  assert.equal(store.config.search_include_archived, true, 'setConfig persists search_include_archived');

  const options = readFileSync(new URL('../extensions/webui/chats-header-controls/options.html', import.meta.url), 'utf8');
  assert.match(
    options,
    /Last activity[\s\S]*Archived in search[\s\S]*search_include_archived[\s\S]*Exclude[\s\S]*Include[\s\S]*>Search<[\s\S]*search_mode/,
    'Archived in search sits between Last activity and Search, keeping Search as the final field',
  );
});

test('search passes include_archived, re-runs on toggle, and auto-reveals archived matches without saving expansion', async () => {
  const { store, pending, contexts } = setup();
  store.archived = { parent: 1700000001, child: 1700000001 };

  // 1. Default Exclude: sends include_archived: false, excludes archived from Folders and Flat search
  store.searchQuery = 'needle';
  const req1 = store.search();
  assert.deepEqual({ ...pending[0].data }, { query: 'needle', include_archived: false });
  pending[0].resolve({ matches: [{ id: 'other', title: false, parts: [{ text: 'needle other', match: true }] }] });
  await req1;

  const foldersExcluded = store.sections('chat', null, true);
  assert.equal(foldersExcluded.length, 1);
  assert.equal(foldersExcluded[0].id, '');
  assert.deepEqual([...foldersExcluded[0].rows.map((r) => r.id)], ['other']);
  assert.equal(foldersExcluded[0].archivedRows.length, 0);

  store.config.folder_view = false;
  const flatExcluded = store.sections('chat', null, true);
  assert.equal(flatExcluded.length, 1);
  assert.equal(flatExcluded[0].pinned, true);
  assert.deepEqual([...flatExcluded[0].rows.map((r) => r.id)], ['other']);
  store.config.folder_view = true;

  // 2. Toggling search_include_archived to true during an active search immediately re-runs search
  const togglePromise = store.setConfig({ search_include_archived: true });
  // Wait for save_config microtask so search() is dispatched
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(pending.length, 2, 'toggling search_include_archived re-runs active search');
  assert.deepEqual({ ...pending[1].data }, { query: 'needle', include_archived: true });
  pending[1].resolve({
    matches: [
      { id: 'child', title: false, parts: [{ text: 'needle in archived child', match: true }] },
      { id: 'other', title: false, parts: [{ text: 'needle other', match: true }] },
    ],
  });
  await togglePromise;

  // Folders view: project folder with only an archived match is still shown with archivedRows populated
  const foldersIncluded = store.sections('chat', null, true);
  const projGroup = foldersIncluded.find((g) => g.id === 'project');
  assert.ok(projGroup, 'folder with matching archived chat appears in search results');
  assert.equal(projGroup.rows.length, 0);
  assert.deepEqual([...projGroup.archivedRows.map((r) => r.id)], ['parent']);
  assert.equal(store.isArchiveOpen('project'), false, 'auto-reveal does not persist archiveExpanded');
  assert.equal(store.isArchiveVisible('project'), true, 'Archived (N) auto-reveals during active included search');

  // Welcome Chats (search = false) remain unaffected
  const welcome = store.sections('chat');
  assert.equal(welcome.find((g) => g.id === 'project').archivedRows.length, 1);

  // Flat mode: matching active rows + matching archivedSection, auto-revealed without persisting
  store.config.folder_view = false;
  const flatIncluded = store.sections('chat', null, true);
  assert.equal(flatIncluded.length, 2);
  assert.equal(flatIncluded[0].pinned, true);
  assert.deepEqual([...flatIncluded[0].rows.map((r) => r.id)], ['other']);
  assert.equal(flatIncluded[1].archivedSection, true);
  assert.deepEqual([...flatIncluded[1].rows.map((r) => r.id)], ['parent']);
  assert.equal(store.isArchiveOpen(null), false, 'flat auto-reveal does not persist archiveExpanded');
  assert.equal(store.isArchiveVisible(null), true, 'flat Archived (N) auto-reveals during active included search');

  // Clearing search collapses Archived (N) back to its persisted collapsed state
  store.clearSearch();
  assert.equal(store.isArchiveOpen('project'), false);
  assert.equal(store.isArchiveVisible('project'), false);
  assert.equal(store.isArchiveOpen(null), false);
  assert.equal(store.isArchiveVisible(null), false);

  // folder-list.html uses isArchiveVisible for rendering Archived (N) contents
  const folderList = readFileSync(new URL('../webui/folder-list.html', import.meta.url), 'utf8');
  assert.ok(folderList.includes('isArchiveVisible(group.id)'), 'Folders view uses isArchiveVisible for auto-reveal');
  assert.ok(folderList.includes('isArchiveVisible(null)'), 'Flat mode uses isArchiveVisible for auto-reveal');
});
