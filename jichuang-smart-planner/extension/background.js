chrome.action.onClicked.addListener(async()=>{
 const url=chrome.runtime.getURL('index.html');
 const tabs=(await chrome.tabs.query({})).filter(tab=>tab.url===url);
 if(tabs[0])await chrome.tabs.update(tabs[0].id,{active:true});
 else await chrome.tabs.create({url});
});
