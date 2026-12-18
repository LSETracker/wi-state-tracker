(function(){
  function esc(s){var d=document.createElement('div');d.textContent=String(s==null?'':s);return d.innerHTML;}
  function card(v){
    return '<article class="card"><h3>'+esc(v.bill)+': '+esc(v.title)+'</h3>'+
      '<p class="muted">'+esc(v.chamber)+' vote '+esc(v.number)+', '+esc(v.session)+' session. Question: '+esc(v.question)+'</p>'+
      '<p class="tally"><span>Aye '+esc(v.ayes)+'</span><span>No '+esc(v.noes)+'</span><span>Not voting '+esc(v.not_voting)+'</span><span>Paired '+esc(v.paired)+'</span></p>'+
      '<p class="muted"><a href="'+esc(v.source)+'">Official record</a></p></article>';
  }
  fetch('data/votes.json').then(function(r){return r.json();}).then(function(d){
    var recent=document.getElementById('recent'), list=document.getElementById('votes'), note=document.getElementById('sample-note');
    if(note&&d.sample) note.hidden=false;
    function show(el,items){ if(el) el.innerHTML=items.length?items.map(card).join(''):'<p>No matching votes.</p>'; }
    show(recent,d.votes.slice(0,10)); show(list,d.votes);
    var q=document.getElementById('q');
    if(q) q.addEventListener('input',function(){
      var t=q.value.trim().toLowerCase();
      show(list,d.votes.filter(function(v){return (v.bill+' '+v.title).toLowerCase().indexOf(t)>-1;}));
    });
  }).catch(function(){
    ['recent','votes'].forEach(function(id){var el=document.getElementById(id); if(el) el.textContent='Could not load vote data.';});
  });
})();
