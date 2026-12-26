"use strict";
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)],page=$("#page");
const esc=t=>String(t??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const hms=s=>{s=Math.floor(s||0);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=String(s%60).padStart(2,"0");return h?`${h}:${String(m).padStart(2,"0")}:${x}`:`${m}:${x}`};
const jour=d=>{const[a,m,j]=(d||"").split("-");return j?new Date(+a,m-1,+j).toLocaleDateString("fr-FR",{weekday:"short",day:"numeric",month:"long",year:"numeric"}):d};
const aujourdhui=()=>{const d=new Date();return new Date(d-d.getTimezoneOffset()*6e4).toISOString().slice(0,10)};
const plat=t=>t.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const COUL=["#1f77b4","#d9822b","#2e8b57","#a64d9b","#c44536","#5b6ee1","#8a7a1f","#0f8b8d","#b0567a","#6b7f3a","#7a5c3e","#4d7ea8"];
const coul=n=>COUL[(n-1)%COUL.length];
async function api(u,o={}){
  if(o.json!==undefined){o.body=JSON.stringify(o.json);o.headers={"Content-Type":"application/json"};delete o.json;o.method??="POST"}
  o.headers={...o.headers,"X-Greffier":"1"};
  let r;try{r=await fetch(u,o)}catch{throw new Error("Greffier s'est arrêté. Fermez cette fenêtre et rouvrez-le depuis le menu Démarrer.")}
  const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(typeof d.detail==="string"?d.detail:"La demande a échoué.");return d}
let tAvis;function avis(t){const a=$("#avis");a.textContent=t;a.classList.add("vu");clearTimeout(tAvis);tAvis=setTimeout(()=>a.classList.remove("vu"),4500)}
const essai=f=>async(...a)=>{try{return await f(...a)}catch(e){avis(e.message)}};
let M=null,A=null,jeton=0,dir=null;

/* ---------- liste ---------- */
const ETATS={traitement:"En traitement",enregistrement:"Enregistrement en cours",interrompu:"Interrompue, à reprendre",erreur:"Échec du traitement"};
async function liste(){const l=await api("/api/reunions");const ici=location.hash.split("/")[2]?.split("?")[0];
  $("#liste").innerHTML=l.map(r=>`<a href="#/reunion/${r.id}" class="${r.id===ici?"ici":""}"><b>${esc(r.titre)}</b><span>${ETATS[r.etat]||`${esc(jour(r.date))}, ${hms(r.duree)}`}</span></a>`).join("")||`<p class="aide" style="padding:0 10px">Vos réunions apparaîtront ici.</p>`;return l}

/* ---------- navigation ---------- */
document.addEventListener("click",e=>{const b=e.target.closest("[data-va]");if(b)location.hash=b.dataset.va;if(!e.target.closest("#bulle,.nom,.v"))ferme()});
document.addEventListener("keydown",e=>{if(e.key==="Escape")ferme()});
$("#fcherche").onsubmit=e=>{e.preventDefault();const q=$("#q").value.trim();if(q)location.hash="#/recherche/"+encodeURIComponent(q)};
addEventListener("beforeunload",e=>{if(dir)e.preventDefault()});
let ancienHash="";
async function route(){
  if(dir&&location.hash!=="#/nouvelle"){history.replaceState(null,"",ancienHash);avis("Un enregistrement est en cours. Terminez-le avant de changer de page.");return}
  ancienHash=location.hash;const j=++jeton;ferme();finEssaiMicro();if(A){A.pause();A=null}M=null;
  const[,p,x]=location.hash.split("/");
  try{const l=await liste(),ins=await suitInstall();if(j!==jeton)return;
    if(p==="bienvenue"||(!p&&(!ins.ecoute_prete||!ins.choix_fait)))return await vueBienvenue();
    if(p==="reunion")await vueReunion(x,j);else if(p==="recherche")await vueRecherche(decodeURIComponent(x||""));
    else if(p==="voix")await vueVoix();else if(p==="reglages")await vueReglages();
    else if(p==="nouvelle"||!l.length)await vueNouvelle();else location.hash="#/reunion/"+l[0].id;
  }catch(e){page.innerHTML=`<div class="colonne"><h1>Cette page n'a pas pu s'ouvrir</h1><p>${esc(e.message)}</p></div>`}}
addEventListener("hashchange",route);

/* ---------- micro ---------- */
const nomMicro=t=>t.replace(/^(par défaut|default|défaut)\s*[-–]\s*/i,"");
async function micros(){const l=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==="audioinput"&&d.deviceId!=="communications"&&d.label);
  return{defaut:l.find(d=>d.deviceId==="default"),liste:l.filter(d=>d.deviceId!=="default")}}
// Ouvre le micro demandé et lui seul : jamais un autre à sa place sans le dire.
async function ouvreMicro(choisi,echo){
  const prend=id=>navigator.mediaDevices.getUserMedia({audio:{...(id?{deviceId:{exact:id}}:{}),echoCancellation:echo,noiseSuppression:false,autoGainControl:true}});
  try{try{return await prend(choisi.id)}catch(e){if(!choisi.id||!["OverconstrainedError","NotFoundError"].includes(e.name))throw e;
      if(!(await micros()).liste.length)(await prend("")).getTracks().forEach(t=>t.stop());   // noms cachés tant que l'accès n'est pas accordé
      const d=(await micros()).liste.find(d=>d.label===choisi.nom);if(!d||d.deviceId===choisi.id)throw e;return await prend(d.deviceId)}}
  catch(e){throw new Error(e.name==="NotAllowedError"?"L'accès au micro est refusé. Autorisez-le dans cette fenêtre et dans Paramètres Windows, Confidentialité, Microphone."
    :e.name==="NotReadableError"?"Ce micro ne répond pas. Une autre application l'utilise peut-être : fermez-la ou choisissez un autre micro."
    :choisi.id?`Le micro « ${choisi.nom} » n'est pas branché. Rebranchez-le ou choisissez-en un autre.`:"Aucun micro n'a été trouvé. Branchez-en un, puis réessayez.")}}
let essaiM=null;
function finEssaiMicro(){const e=essaiM;essaiM=null;if(!e)return;e.fini=true;clearInterval(e.t);e.flux?.getTracks().forEach(t=>t.stop());e.cx?.close();
  const n=$("#nivmic");if(n){n.hidden=true;$("i",n).style.width=0;$("#testmic").textContent="Tester le micro";$("#etatmic").textContent=""}}
async function essaieMicro(choisi){finEssaiMicro();const e=essaiM={};$("#testmic").textContent="Arrêter le test";
  try{const flux=await ouvreMicro(choisi,false);if(e.fini)return flux.getTracks().forEach(t=>t.stop());
    e.flux=flux;e.cx=new AudioContext();const an=e.cx.createAnalyser();e.cx.createMediaStreamSource(flux).connect(an);await e.cx.resume();if(e.fini)return;
    const buf=new Float32Array(an.fftSize),nom=nomMicro(flux.getAudioTracks()[0].label);let muet=performance.now(),vu=false;$("#nivmic").hidden=false;
    flux.getAudioTracks()[0].onended=()=>{if(!e.fini){finEssaiMicro();avis("Ce micro vient d'être débranché.")}};
    e.t=setInterval(()=>{an.getFloatTimeDomainData(buf);let m=0;for(const x of buf)m=Math.max(m,Math.abs(x));if(m>.01){muet=performance.now();vu=true}
      $("#nivmic i").style.width=Math.min(100,m*140)+"%";const t=performance.now()-muet>5000?`Aucun son sur ${nom}. Essayez un autre micro.`:vu?`${nom} capte bien le son.`:"Parlez : la barre doit bouger.",z=$("#etatmic");if(z.textContent!==t)z.textContent=t},120);
  }catch(x){if(!e.fini){finEssaiMicro();throw x}}}

/* ---------- nouvelle réunion ---------- */
async function vueNouvelle(){const g=await api("/api/reglages");let mode="salle";
  if(g.moteur!=="mistral"&&!g.modeles){return vueBienvenue()}
  page.innerHTML=`<div class="colonne"><h1>Nouvelle réunion</h1>
  <div class="voies">
   <button data-m="salle"><b>En salle</b><span>Enregistre le micro du PC</span></button>
   <button data-m="teams"><b>Teams ou visio</b><span>Enregistre votre micro et le son du PC</span></button>
   <button data-m="fichier"><b>Fichier audio</b><span>Dictaphone du téléphone, vidéo, MP3…</span></button></div>
  <form id="fn"><div class="depot champ" hidden><input type="file" id="fic" accept="audio/*,video/*,.m4a,.mp3,.wav,.ogg,.opus,.aac,.amr,.3gp,.mkv"><label for="fic">Choisir un fichier</label> ou le déposer ici<p class="aide" id="nomfic"></p></div>
  <p class="note" id="info"></p>
  <div class="champ" id="chmic"><label for="mic">Micro</label><div class="micro"><select id="mic"></select><button type="button" id="testmic">Tester le micro</button></div><div class="niveau" id="nivmic" hidden><i></i></div><p class="aide" id="etatmic" role="status"></p><p class="aide alerte" id="absmic" hidden></p></div>
  <div class="champ"><label for="ti">Titre</label><input id="ti" placeholder="Réunion de chantier n° 12"></div>
  <div class="duo"><div class="champ"><label for="da">Date</label><input type="date" id="da" value="${aujourdhui()}"></div>
  <div class="champ"><label for="nb">Nombre de participants</label><input type="number" id="nb" min="1" max="30" placeholder="Détecté automatiquement"></div></div>
  <div class="champ"><label for="co">Contexte</label><textarea id="co" rows="3" placeholder="Ordre du jour, participants attendus, sigles utiles…"></textarea><p class="aide">Facultatif. Aide à rédiger le compte rendu et à retrouver les noms.</p></div>
  <button class="principal" id="go"></button></form></div>`;
  const infos={salle:"Prévenez les participants que la réunion est enregistrée. Placez le micro au centre de la table.",
   teams:"Prévenez les participants que la réunion est enregistrée. Le navigateur demandera quoi partager : choisissez « Écran entier » et activez le partage du son. Un casque évite les échos.",
   fichier:"Le fichier est copié dans Greffier, l'original n'est pas modifié."};
  const choix=m=>{mode=m;$$(".voies button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.m===m));$(".depot").hidden=m!=="fichier";$("#chmic").hidden=m==="fichier";if(m==="fichier")finEssaiMicro();$("#info").textContent=infos[m];$("#go").textContent=m==="fichier"?"Traiter le fichier":"Démarrer l'enregistrement"};
  $$(".voies button").forEach(b=>b.onclick=()=>choix(b.dataset.m));choix("salle");
  let choisi={id:g.micro_id,nom:g.micro_nom};
  const remplit=async()=>{const s=$("#mic");if(!s)return;const{defaut,liste}=await micros();if(!$("#mic"))return;let ici={id:"",nom:""},absent="";
    if(choisi.id){const d=liste.find(d=>d.deviceId===choisi.id)||liste.find(d=>d.label===choisi.nom);if(d)ici={id:d.deviceId,nom:d.label};else if(liste.length)absent=choisi.nom;else ici=choisi}
    const o=(id,t)=>`<option value="${esc(id)}">${esc(t)}</option>`;
    s.innerHTML=o("","Micro par défaut de Windows"+(defaut?` : ${nomMicro(defaut.label)}`:""))+liste.map(d=>o(d.deviceId,d.label)).join("")+(ici.id&&!liste.length?o(ici.id,ici.nom):"")+(liste.length?"":`<option disabled>Testez le micro pour voir les autres</option>`);
    s.value=ici.id;s._ici=ici;$("#absmic").hidden=!absent;$("#absmic").textContent=absent?`« ${absent} » n'est pas branché : le micro par défaut sera utilisé.`:""};
  await remplit();navigator.mediaDevices.ondevicechange=()=>remplit();
  const teste=essai(async()=>{try{await essaieMicro($("#mic")._ici)}finally{await remplit()}});
  $("#testmic").onclick=()=>essaiM?finEssaiMicro():teste();
  $("#mic").onchange=essai(async()=>{const s=$("#mic");choisi={id:s.value,nom:s.value?s.selectedOptions[0].textContent:""};s._ici=choisi;$("#absmic").hidden=true;teste();await api("/api/reglages",{json:{micro_id:choisi.id,micro_nom:choisi.nom}})});
  const d=$(".depot"),fic=$("#fic");let fichier=null;const pris=f=>{if(!f)return;fichier=f;$("#nomfic").textContent=`${f.name} (${(f.size/1048576).toFixed(1).replace(".",",")} Mo)`;if(!$("#ti").value)$("#ti").value=f.name.replace(/\.[^.]+$/,"")};
  fic.onchange=()=>pris(fic.files[0]);d.ondragover=e=>{e.preventDefault();d.classList.add("sur")};d.ondragleave=()=>d.classList.remove("sur");d.ondrop=e=>{e.preventDefault();d.classList.remove("sur");pris(e.dataTransfer.files[0])};
  $("#fn").onsubmit=async e=>{e.preventDefault();const b=$("#go");b.disabled=true;const v={titre:$("#ti").value,date:$("#da").value,contexte:$("#co").value,nombre:$("#nb").value||0,moteur:g.moteur};
    try{if(mode==="fichier"){if(!fichier)throw new Error("Choisissez d'abord un fichier audio.");b.textContent="Copie du fichier…";const f=new FormData();f.append("fichier",fichier);for(const k in v)f.append(k,v[k]);const r=await api("/api/reunions",{method:"POST",body:f});location.hash="#/reunion/"+r.id}
    else{const mic=$("#mic")._ici;finEssaiMicro();await enregistre(mode,v,mic)}}catch(x){avis(x.message);b.disabled=false;choix(mode);remplit()}}}

/* ---------- enregistrement ---------- */
async function enregistre(mode,v,mic){
  const flux=[];let ecran=null,nom="";
  const stop=()=>flux.forEach(f=>f.getTracks().forEach(t=>t.stop()));
  try{
    if(mode==="teams"){try{ecran=await navigator.mediaDevices.getDisplayMedia({video:true,audio:{suppressLocalAudioPlayback:false},systemAudio:"include"})}catch{throw new Error("Le partage a été annulé. Il est nécessaire pour enregistrer le son de Teams.")}
      flux.push(ecran);if(!ecran.getAudioTracks().length)throw new Error("Le son du PC n'est pas partagé. Recommencez et activez l'option de partage du son.")}
    const f=await ouvreMicro(mic,mode==="teams");flux.push(f);nom=nomMicro(f.getAudioTracks()[0].label);
  }catch(e){stop();throw e}
  const cx=new AudioContext(),sortie=cx.createMediaStreamDestination(),an=cx.createAnalyser();await cx.resume();
  flux.forEach(f=>{const s=cx.createMediaStreamSource(new MediaStream(f.getAudioTracks()));s.connect(sortie);s.connect(an)});
  let id;try{({id}=await api("/api/enregistrement",{json:v}))}catch(e){stop();cx.close();throw e}
  const type=["audio/webm;codecs=opus","audio/webm"].find(t=>MediaRecorder.isTypeSupported(t));
  const r=new MediaRecorder(sortie.stream,{mimeType:type,audioBitsPerSecond:64000});
  // Les morceaux partent un par un, dans l'ordre : un plantage ne fait perdre que les dernières secondes.
  const file=[];let envoi=null,pb=false;
  const pousse=()=>envoi??=(async()=>{while(file.length){try{await api(`/api/enregistrement/${id}/morceau`,{method:"POST",body:file[0]});file.shift();if(pb){pb=false;avis("La sauvegarde a repris.")}}catch(e){if(!pb){pb=true;avis("Sauvegarde en attente. "+e.message)}await new Promise(r=>setTimeout(r,2000))}}envoi=null})();
  r.ondataavailable=e=>{if(e.data.size){file.push(e.data);pousse()}};
  let ecoule=0,t0=performance.now(),pause=false;dir=r;r.start(5000);
  page.innerHTML=`<div class="colonne direct"><h1>${esc(v.titre||"Réunion en cours")}</h1><time>0:00</time><div class="niveau"><i></i></div><p class="aide" id="etatson">Le niveau doit bouger quand quelqu'un parle.</p><p class="aide">Micro : ${esc(nom)}${mode==="teams"?", avec le son du PC":""}</p>
   <p style="margin-top:26px"><button id="pau">Mettre en pause</button> <button class="principal" id="fin">Terminer et transcrire</button></p></div>`;
  const buf=new Float32Array(an.fftSize);let muet=performance.now();
  const boucle=setInterval(()=>{an.getFloatTimeDomainData(buf);let m=0;for(const x of buf)m=Math.max(m,Math.abs(x));if(m>.01||pause)muet=performance.now();
    const n=$(".niveau i");if(n){n.style.width=Math.min(100,m*140)+"%";$(".direct time").textContent=hms((ecoule+(pause?0:performance.now()-t0))/1000);$("#etatson").textContent=pause?"En pause.":performance.now()-muet>15000?"Aucun son depuis 15 secondes. Vérifiez le micro.":"Le niveau doit bouger quand quelqu'un parle."}},120);
  $("#pau").onclick=()=>{pause=!pause;if(pause){ecoule+=performance.now()-t0;r.pause()}else{t0=performance.now();r.resume()}$("#pau").textContent=pause?"Reprendre":"Mettre en pause"};
  let fini=false;const fin=async()=>{if(fini)return;fini=true;$("#fin").disabled=$("#pau").disabled=true;$("#fin").textContent="Sauvegarde…";clearInterval(boucle);
    await new Promise(ok=>{r.onstop=ok;r.stop()});while(file.length||envoi)await pousse();stop();cx.close();dir=null;
    try{await api(`/api/reunions/${id}/traiter`,{method:"POST"})}catch(e){avis(e.message)}location.hash="#/reunion/"+id};
  $("#fin").onclick=fin;flux.forEach(f=>f.getAudioTracks().forEach(t=>t.onended=()=>{avis("Une source audio s'est arrêtée : l'enregistrement est terminé et sauvegardé.");fin()}))}

/* ---------- réunion ---------- */
async function vueReunion(id,j){
  id=id.split("?")[0];const but=+new URLSearchParams(location.hash.split("?")[1]).get("t");
  const m=await api("/api/reunions/"+id);if(j!==jeton)return;M=m;
  if(!m.segments.length||m.etat==="traitement"){attente(id,j);return}
  dessine(but)}
function attente(id,j){
  const affiche=e=>{const fini=e.etat==="erreur"||e.etat==="interrompu"||e.etat==="enregistrement";
    page.innerHTML=`<div class="colonne"><h1>${esc(M.titre)}</h1>${fini?`<p class="note non">${esc(e.erreur||(e.etat==="enregistrement"?"Cette réunion est en cours d'enregistrement dans une autre fenêtre.":"L'enregistrement a été interrompu. Ce qui a été capté est sauvegardé."))}</p><button class="principal" id="re">Traiter l'enregistrement</button> <button id="sup">Supprimer</button>`
    :`<p>${esc(e.etape||"En attente")}</p><div class="jauge"><i style="width:${e.avancement*100}%"></i></div><p class="aide">Vous pouvez quitter cette page, le traitement continue tant que Greffier est ouvert.</p>`}</div>`;
    if(fini){$("#re").onclick=essai(async()=>{await api(`/api/reunions/${id}/traiter`,{method:"POST"});route()});$("#sup").onclick=()=>supprime(id)}return fini};
  if(affiche(M))return;
  const t=async()=>{if(j!==jeton)return;let e;try{e=await api(`/api/reunions/${id}/etat`)}catch{return setTimeout(t,2500)}if(j!==jeton)return;if(e.etat==="pret")return route();if(!affiche(e))setTimeout(t,900);else liste()};setTimeout(t,700)}
const supprime=essai(async id=>{if(!confirm("Supprimer définitivement cette réunion, son audio et sa transcription ?"))return;await api("/api/reunions/"+id,{method:"DELETE"});location.hash="#/";route()});
const inconnu=n=>/^Intervenant \d+$/.test(n);
const nomDe=n=>M.intervenants.find(i=>i.num===n)?.nom||"?";
function dessine(but=0){
  const D=M.duree||1,temps={};M.segments.forEach(s=>temps[s.voix]=(temps[s.voix]||0)+s.fin-s.debut);const tot=Object.values(temps).reduce((a,b)=>a+b,0)||1;
  const R=M.rapport,deb=Object.fromEntries(M.segments.map(s=>[s.ordre,s.debut]));
  const rep=R?[["decisions","","decision"],["actions","a","action"],["rejets","r","point"]].flatMap(([k,c,t])=>R[k].filter(x=>x.refs[0]in deb).map(x=>`<button class="${c}" style="left:${deb[x.refs[0]]/D*100}%" data-t="${deb[x.refs[0]]}" title="${esc(x[t])}" aria-label="${esc(x[t])}"></button>`)).join(""):"";
  const sansNom=M.intervenants.filter(i=>inconnu(i.nom)).length;
  page.innerHTML=`<div class="reunion"><header class="tete"><div class="titre"><div><h1 contenteditable="true" spellcheck="false" id="titre">${esc(M.titre)}</h1><p class="meta" style="margin-bottom:0">${esc(jour(M.date))}, ${hms(M.duree)}, ${M.intervenants.length} voix ${sansNom?`dont ${sansNom} à nommer (cliquez sur un nom)`:""}</p></div>
   <div class="outils"><button id="nbv">Corriger le nombre de voix</button><a href="/api/reunions/${M.id}/export.docx"><button tabindex="-1">Exporter en Word</button></a><button id="sup">Supprimer</button></div></div>
   <div class="portee">${M.intervenants.map(i=>`<button class="nom ${inconnu(i.nom)?"flou":""}" data-i="${i.num}" style="--c:${coul(i.num)}" title="Nommer cette voix"><i></i><span>${esc(i.nom)}</span>${i.nom_propose?`<b class="doute" title="Voix peut-être reconnue">?</b>`:`<small>${Math.round((temps[i.num]||0)/tot*100)} %</small>`}</button><div class="piste" style="--c:${coul(i.num)}">${M.segments.filter(s=>s.voix===i.num).map(s=>`<i style="left:${s.debut/D*100}%;width:${(s.fin-s.debut)/D*100}%"></i>`).join("")}</div>`).join("")}
   ${rep?`<div class="legende"><span><i></i>Décision</span><span><i class="a"></i>Action</span><span><i class="r"></i>Rejet</span></div><div class="reperes">${rep}</div>`:""}<div id="tete-lecture"></div></div>
   ${M.audio?`<div class="lecteur"><button id="jouer">Écouter</button><time>0:00 / ${hms(D)}</time><input type="range" id="pos" min="0" max="${D}" step="0.1" value="0" aria-label="Position"><select id="vit" aria-label="Vitesse"><option value="1">1×</option><option value="1.25">1,25×</option><option value="1.5">1,5×</option><option value="2">2×</option></select><button class="lien" id="effa">Effacer l'audio</button></div>`:`<p class="aide">L'audio a été effacé. La transcription reste disponible.</p>`}
   <div class="onglets"><button data-v="rapport" aria-pressed="true">Compte rendu</button><button data-v="texte" aria-pressed="false">Transcription</button></div></header>
   <div class="corps" data-vue="rapport"><div class="volet" id="vr"></div><div class="volet" id="vt"><div class="barre"><input type="search" id="filtre" placeholder="Chercher dans cette réunion" aria-label="Chercher dans cette réunion"><span id="nbf"></span><button id="prec" aria-label="Résultat précédent" hidden>↑</button><button id="suiv" aria-label="Résultat suivant" hidden>↓</button></div><div id="segs"></div></div></div></div>`;
  rapport();segs();
  if(M.audio){A=new Audio(`/api/reunions/${M.id}/audio`);A.preload="metadata";const J=$("#jouer");J.onclick=()=>A.paused?A.play():A.pause();A.onplay=()=>{J.textContent="Pause";boucle()};A.onpause=()=>J.textContent="Écouter";A.onseeked=A.ontimeupdate=suit;$("#pos").oninput=e=>A.currentTime=+e.target.value;$("#vit").onchange=e=>A.playbackRate=+e.target.value;
    $("#effa").onclick=essai(async()=>{if(!confirm("Effacer l'audio ? Le texte reste, mais vous ne pourrez plus réécouter, corriger le nombre de voix ni mémoriser un timbre."))return;await api(`/api/reunions/${M.id}/audio`,{method:"DELETE"});route()})}
  $$(".piste").forEach(p=>p.onclick=e=>{const b=p.getBoundingClientRect();va((e.clientX-b.left)/b.width*D)});
  $$(".reperes button").forEach(b=>b.onclick=()=>va(+b.dataset.t,true));
  $$(".nom").forEach(b=>b.onclick=()=>bulleNom(+b.dataset.i,b));
  $$(".onglets button").forEach(b=>b.onclick=()=>vue(b.dataset.v));
  $("#titre").onblur=essai(async e=>{const t=e.target.textContent.trim();if(t&&t!==M.titre){M.titre=t;await api("/api/reunions/"+M.id,{method:"PATCH",json:{titre:t}});liste()}else e.target.textContent=M.titre});entree($("#titre"));
  $("#sup").onclick=()=>supprime(M.id);$("#nbv").onclick=e=>bulleNombre(e.currentTarget);
  $("#filtre").oninput=filtre;$("#filtre").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();saute(e.shiftKey?-1:1)}};$("#prec").onclick=()=>saute(-1);$("#suiv").onclick=()=>saute(1);
  if(M.erreur)$("#vr").insertAdjacentHTML("afterbegin",`<p class="note non">${esc(M.erreur)}${/Réglages/.test(M.erreur)?`<br><button data-va="#/reglages">Ouvrir Réglages</button>`:""}</p>`);
  suit();if(but)va(but,true)}
const vue=v=>{$(".corps").dataset.vue=v;$$(".onglets button").forEach(x=>x.setAttribute("aria-pressed",x.dataset.v===v))};
const entree=el=>el.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();el.blur()}};
function va(t,vise){if(A){A.currentTime=t}else suit(null,t);
  if(vise){vue("texte");const s=[...M.segments].reverse().find(s=>s.debut<=t+.06)||M.segments[0],el=$(`.seg[data-s="${s.id}"]`);$$(".vise").forEach(x=>x.classList.remove("vise"));el.classList.add("vise");el.scrollIntoView({block:"center",behavior:"smooth"})}}
function boucle(){if(A&&!A.paused){suit();requestAnimationFrame(boucle)}}
let actif=null;
function suit(_,force){if(!M||!$("#tete-lecture"))return;const t=force??(A?A.currentTime:0),D=M.duree||1,p=$(".piste"),z=$("#tete-lecture");if(p)z.style.left=p.offsetLeft+p.offsetWidth*Math.min(1,t/D)+"px";
  if($("#pos")){$("#pos").value=t;$(".lecteur time").textContent=`${hms(t)} / ${hms(D)}`}
  let s=null;for(const x of M.segments){if(x.debut<=t+.02)s=x;else break}if(!s||(t===0&&(!A||A.paused)))return;const el=$(`.seg[data-s="${s.id}"]`);if(!el)return;
  if(actif!==el){actif?.classList.remove("actif");actif=el;el.classList.add("actif");if(A&&!A.paused&&!$("#filtre").value&&!$(".edition")){const r=el.getBoundingClientRect(),v=$("#vt").getBoundingClientRect();if(r.bottom>v.bottom-40||r.top<v.top+60)el.scrollIntoView({block:"center",behavior:"smooth"})}}
  if(!$("#filtre").value){const w=$$("p b",el);let k=-1;s.mots.forEach((m,i)=>{if(m[0]<=t+.05)k=i});w.forEach((b,i)=>b.classList.toggle("m",i===k&&A&&!A.paused))}}

/* transcription */
const alignes=s=>s.mots.length&&s.mots.map(m=>m[1]).join(" ")===s.texte;
const corpsSeg=s=>alignes(s)?s.mots.map(m=>`<b style="font-weight:inherit" data-t="${m[0]}">${esc(m[1])}</b>`).join(" "):esc(s.texte);
function segs(){let av=null;$("#segs").innerHTML=M.segments.map(s=>{const h=`<div class="seg ${s.voix===av?"suite":""}" data-s="${s.id}" style="--c:${coul(s.voix)}"><button class="h" data-t="${s.debut}" title="Écouter ce passage">${hms(s.debut)}</button><div><button class="v" data-i="${s.voix}">${esc(nomDe(s.voix))}</button><p>${corpsSeg(s)}</p></div><button class="lien ed">Corriger</button></div>`;av=s.voix;return h}).join("");
  $("#segs").onclick=e=>{const t=e.target.closest("[data-t]");if(t){va(+t.dataset.t);if(A&&t.classList.contains("h"))A.play();return}const v=e.target.closest(".v");if(v)return bulleNom(+v.dataset.i,v);const c=e.target.closest(".ed");if(c)edite(M.segments.find(s=>s.id===+c.closest(".seg").dataset.s),c.closest(".seg"))}}
function edite(s,el){el.innerHTML=`<button class="h">${hms(s.debut)}</button><div class="edition"><select aria-label="Intervenant">${M.intervenants.map(i=>`<option value="${i.num}" ${i.num===s.voix?"selected":""}>${esc(i.nom)}</option>`).join("")}<option value="0">Nouvel intervenant</option></select><textarea aria-label="Texte">${esc(s.texte)}</textarea><div><button class="principal ok">Enregistrer la correction</button><button class="an">Annuler</button></div></div>`;
  $("textarea",el).focus();$(".h",el).onclick=e=>{e.stopPropagation();va(s.debut);A?.play()};$(".an",el).onclick=e=>{e.stopPropagation();segs()};
  $(".ok",el).onclick=essai(async e=>{e.stopPropagation();await api("/api/segments/"+s.id,{json:{texte:$("textarea",el).value,voix:+$("select",el).value}});await recharge();avis("Correction enregistrée.")})}
async function recharge(){const t=A?.currentTime||0,h=$("#vt")?.scrollTop,r=$("#vr")?.scrollTop,v=$(".corps")?.dataset.vue;A?.pause();M=await api("/api/reunions/"+M.id);dessine();if(A)A.currentTime=t;if(v)vue(v);$("#vt").scrollTop=h;$("#vr").scrollTop=r}
let trouves=[],courant=-1;
function filtre(){const q=plat($("#filtre").value.trim());trouves=[];courant=-1;M.segments.forEach(s=>{const p=$(`.seg[data-s="${s.id}"] p`);if(!p)return;if(!q){p.innerHTML=corpsSeg(s);return}
    // Correspondance sans accents, reportée sur le texte d'origine caractère par caractère.
    let pl="",pos=[];[...s.texte].forEach((c,i)=>{for(const x of plat(c)){pl+=x;pos.push(i)}});const ch=[...s.texte];let k=0,h="",d=0;
    while((k=pl.indexOf(q,k))>=0){const a=pos[k],b=pos[k+q.length-1]+1;h+=esc(ch.slice(d,a).join(""))+`<mark>${esc(ch.slice(a,b).join(""))}</mark>`;d=b;k+=q.length}p.innerHTML=h+esc(ch.slice(d).join(""))});
  trouves=q?$$("#segs mark"):[];$("#nbf").textContent=q?`${trouves.length} résultat${trouves.length>1?"s":""}`:"";$("#prec").hidden=$("#suiv").hidden=trouves.length<2;if(trouves.length)saute(1)}
function saute(n){if(!trouves.length)return;courant=(courant+n+trouves.length)%trouves.length;const el=trouves[courant].closest(".seg");$$(".vise").forEach(x=>x.classList.remove("vise"));el.classList.add("vise");el.scrollIntoView({block:"center",behavior:"smooth"});if(A)A.currentTime=M.segments.find(s=>s.id===+el.dataset.s).debut;if(trouves.length>1)$("#nbf").textContent=`${courant+1} sur ${trouves.length}`}

/* compte rendu */
function rapport(){const v=$("#vr"),R=M.rapport,sn=M.intervenants.filter(i=>inconnu(i.nom)).length;
  if(!R){v.innerHTML=`<h2>Compte rendu</h2><p>Sujets, décisions, actions, échéances, adhésions et rejets, chacun relié au passage qui le prouve.</p>${sn?`<p class="note">${sn} voix à nommer. Vous pouvez rédiger maintenant : les noms seront reportés dans le compte rendu.</p>`:""}<button class="principal" id="red">Rédiger le compte rendu</button>`;$("#red").onclick=redige;return}
  const ref=r=>r.map(n=>{const s=M.segments.find(s=>s.ordre===n);return s?`<button class="ref" data-t="${s.debut}" title="${esc(nomDe(s.voix)+" : "+s.texte.slice(0,160))}">${hms(s.debut)}</button>`:""}).join("");
  const ed=(c,t,b="span")=>`<${b} contenteditable="true" data-c="${c}">${esc(t)}</${b}>`;const ot=c=>`<button class="oter" data-o="${c}" aria-label="Retirer">✕</button>`;
  const S=(t,h)=>h?`<section><h2>${t}</h2>${h}</section>`:"",U=(l,f)=>l.length?`<ul>${l.map(f).join("")}</ul>`:"";
  const infos=M.rapport_infos;
  v.innerHTML=`${M.rapport_perime?`<p class="note">La transcription a changé depuis la rédaction.<br><button id="red">Rédiger à nouveau</button></p>`:""}
  ${R.identites.length?`<div class="note"><b>Noms entendus dans la réunion</b>${R.identites.map((i,k)=>`<div>${esc(i.intervenant)} serait ${esc(i.nom)} ${ref(i.refs)}<br><span class="avis">${esc(i.indice)}</span><br><button data-id="${k}">Nommer ${esc(i.nom)}</button></div>`).join("")}</div>`:""}
  <div class="rapport">${S("Résumé",ed("resume",R.resume,"p"))}
  ${S("Décisions",U(R.decisions,(x,i)=>`<li class="${x.statut==="actée"?"oui":"doute"}">${ed(`decisions.${i}.decision`,x.decision)} ${x.statut==="actée"?"":`<span class="avis">(à confirmer)</span>`} ${ref(x.refs)}${ot(`decisions.${i}`)}</li>`))}
  ${S("Actions",R.actions.length?`<table><thead><tr><th style="width:56%">Action</th><th>Responsable</th><th>Échéance</th></tr></thead><tbody>${R.actions.map((x,i)=>`<tr><td>${ed(`actions.${i}.action`,x.action)} ${ref(x.refs)}</td><td>${ed(`actions.${i}.responsable`,x.responsable)}</td><td>${ed(`actions.${i}.echeance`,x.echeance)}${ot(`actions.${i}`)}</td></tr>`).join("")}</tbody></table>`:"")}
  ${S("Dates à retenir",U(R.echeances,(x,i)=>`<li>${ed(`echeances.${i}.date`,x.date,"b")} ${ed(`echeances.${i}.quoi`,x.quoi)} ${ref(x.refs)}${ot(`echeances.${i}`)}</li>`))}
  ${S("Points d'adhésion",U(R.adhesions,(x,i)=>`<li class="oui">${ed(`adhesions.${i}.point`,x.point)} <span class="qui">${esc(x.qui)}</span> ${ref(x.refs)}${ot(`adhesions.${i}`)}</li>`))}
  ${S("Réserves et rejets",U(R.rejets,(x,i)=>`<li class="non">${ed(`rejets.${i}.point`,x.point)} <span class="qui">${esc(x.qui)}</span>${x.motif?`<br>${ed(`rejets.${i}.motif`,x.motif)}`:""} ${ref(x.refs)}${ot(`rejets.${i}`)}</li>`))}
  ${S("Sujets abordés",R.sujets.map((x,i)=>`<h3>${ed(`sujets.${i}.titre`,x.titre)}</h3><p>${ed(`sujets.${i}.synthese`,x.synthese)} ${ref(x.refs)}</p>${U(x.positions,(p,k)=>`<li class="${{pour:"oui",contre:"non","réservé":"non"}[p.avis]||""}"><span class="qui">${esc(p.qui)}</span> <span class="avis">(${esc(p.avis)})</span> ${ed(`sujets.${i}.positions.${k}.argument`,p.argument)} ${ref(p.refs)}${ot(`sujets.${i}.positions.${k}`)}</li>`)}`).join(""))}
  ${S("Questions ouvertes",U(R.questions_ouvertes,(x,i)=>`<li class="doute">${ed(`questions_ouvertes.${i}.question`,x.question)} ${ref(x.refs)}${ot(`questions_ouvertes.${i}`)}</li>`))}
  </div><p class="aide">Rédigé par ${esc(infos?.modele)} ${infos?.local?"sur ce PC":"par API"} le ${esc(infos?.date)}. Cliquez sur un texte pour le modifier. Vérifiez les points importants avec les repères horaires. ${M.rapport_perime?"":`<button class="lien" id="red">Rédiger à nouveau</button>`}</p>`;
  $("#red").onclick=redige;const garde=essai(()=>api(`/api/reunions/${M.id}/rapport`,{method:"PUT",json:M.rapport}));
  const cible=c=>{const p=c.split("."),f=p.pop();return[p.reduce((o,k)=>o[k],M.rapport),f]};
  $$("[data-c]",v).forEach(el=>{entree(el);el.onblur=()=>{const[o,k]=cible(el.dataset.c),t=el.textContent.trim();if(o[k]!==t){o[k]=t;garde()}}});
  $$("[data-o]",v).forEach(b=>b.onclick=async()=>{const[o,k]=cible(b.dataset.o);o.splice(+k,1);await garde();const h=v.scrollTop;rapport();v.scrollTop=h});
  $$(".ref",v).forEach(b=>b.onclick=()=>{va(+b.dataset.t,true);A?.play()});
  $$("[data-id]",v).forEach(b=>b.onclick=()=>{const i=M.rapport.identites[+b.dataset.id],n=M.intervenants.find(x=>x.nom===i.intervenant);if(n)bulleNom(n.num,b,i.nom)})}
const redige=essai(async()=>{if(M.rapport&&!confirm("Rédiger à nouveau ? Vos modifications du compte rendu seront remplacées."))return;await api(`/api/reunions/${M.id}/rapport`,{method:"POST"});route()});

/* bulles */
function ferme(){$("#bulle").hidden=true}
function place(b,anc){b.hidden=false;const r=anc.getBoundingClientRect(),h=b.offsetHeight;b.style.left=Math.max(8,Math.min(innerWidth-b.offsetWidth-8,r.left))+"px";b.style.top=Math.max(8,r.bottom+6+h>innerHeight?Math.min(innerHeight-h-8,r.top-h-6):r.bottom+6)+"px"}
const bulleNom=essai(async(n,anc,sugg)=>{const i=M.intervenants.find(x=>x.num===n),b=$("#bulle"),r=anc.getBoundingClientRect(),fixe={getBoundingClientRect:()=>r},gens=await api("/api/personnes");
  const ex=M.segments.filter(s=>s.voix===n).sort((a,c)=>(c.fin-c.debut)-(a.fin-a.debut)).slice(0,3),aut=M.intervenants.filter(x=>x.num!==n);let e=0;
  b.innerHTML=`<form><div class="champ"><label for="bn">Qui parle ?</label><input id="bn" list="gens" autocomplete="off" value="${esc(sugg||i.nom_propose||(inconnu(i.nom)?"":i.nom))}" placeholder="Prénom Nom"><datalist id="gens">${gens.map(g=>`<option value="${esc(g.nom)}">`).join("")}</datalist>${i.nom_propose?`<p class="aide">Ressemble à ${esc(i.nom_propose)} (${Math.round(i.score*100)} %). À confirmer.</p>`:i.score&&!i.confirme?`<p class="aide">Voix reconnue automatiquement (${Math.round(i.score*100)} %).</p>`:""}</div>
  ${M.audio?`<label class="coche champ"><input type="checkbox" id="bm" ${i.memorise?"checked":""}><span>Mémoriser cette voix pour la reconnaître la prochaine fois<br><span class="aide">Avec l'accord de la personne : c'est une donnée biométrique.</span></span></label>`:""}
  <div class="rang"><button class="principal">Enregistrer</button>${M.audio?`<button type="button" id="be">Écouter un extrait</button>`:""}</div></form>
  ${aut.length?`<hr><label for="bf">Même personne qu'une autre voix ?</label><div class="rang"><select id="bf">${aut.map(x=>`<option value="${x.num}">${esc(x.nom)}</option>`).join("")}</select><button id="bg">Fusionner</button></div>`:""}`;
  place(b,fixe);$("#bn").select();
  let fin;if($("#be"))$("#be").onclick=()=>{const s=ex[e++%ex.length];A.currentTime=s.debut;A.play();clearTimeout(fin);fin=setTimeout(()=>A?.pause(),Math.min(7,s.fin-s.debut)*1000)};
  $("form",b).onsubmit=essai(async ev=>{ev.preventDefault();const nom=$("#bn").value.trim(),mem=$("#bm")?.checked||false,p=$("form .principal",b);p.disabled=true;try{await api(`/api/reunions/${M.id}/intervenants/${n}`,{json:{nom,memoriser:mem}})}finally{p.disabled=false}ferme();await recharge();avis(mem?`${nom} : voix mémorisée.`:`${nom} : nom enregistré.`)});
  if($("#bg"))$("#bg").onclick=essai(async()=>{const vers=+$("#bf").value;if(!confirm(`Fusionner ${i.nom} avec ${nomDe(vers)} ?`))return;await api(`/api/reunions/${M.id}/fusion`,{json:{de:n,vers}});ferme();await recharge();avis("Voix fusionnées.")})});
function bulleNombre(anc){setTimeout(()=>{const b=$("#bulle");b.innerHTML=`<form><div class="champ"><label for="bx">Combien de personnes ont parlé ?</label><input type="number" id="bx" min="1" max="30" value="${M.intervenants.length}" required><p class="aide">Les voix sont séparées à nouveau, sans refaire la transcription. Les noms déjà donnés sont conservés quand c'est possible.</p></div><button class="principal">Séparer à nouveau</button></form>`;place(b,anc);$("#bx").select();$("form",b).onsubmit=essai(async e=>{e.preventDefault();await api(`/api/reunions/${M.id}/separer`,{json:{nombre:+$("#bx").value}});ferme();route()})})}

/* ---------- recherche, voix, réglages ---------- */
async function vueRecherche(q){$("#q").value=q;const l=await api("/api/recherche?q="+encodeURIComponent(q));
  page.innerHTML=`<div class="colonne"><h1>${l.length?`${l.length}${l.length===200?" premiers":""} passage${l.length>1?"s":""} pour « ${esc(q)} »`:`Aucun passage pour « ${esc(q)} »`}</h1>${l.map(r=>`<a class="resultat" href="#/reunion/${r.reunion}?t=${r.debut+.05}"><span>${esc(r.titre)}, ${esc(jour(r.date))}, ${hms(r.debut)}</span><p>${esc(r.nom)} : ${esc(r.extrait).replaceAll("\u0001","<mark>").replaceAll("\u0002","</mark>")}</p></a>`).join("")||"<p>Essayez un mot plus court ou une autre orthographe.</p>"}</div>`}
async function vueVoix(){const l=await api("/api/personnes");page.innerHTML=`<div class="colonne"><h1>Voix mémorisées</h1><p class="aide" style="margin-bottom:18px">Ces timbres servent à reconnaître les participants. Ils restent sur ce PC. Plus une personne est mémorisée dans des réunions différentes, plus la reconnaissance est fiable.</p>${l.map(p=>`<div class="ligne"><div><b>${esc(p.nom)}</b><span>${p.reunions} réunion${p.reunions>1?"s":""}, ${Math.round(p.secondes)} s de voix</span></div><button data-p="${p.id}">Oublier cette voix</button></div>`).join("")||"<p>Aucune voix mémorisée. Dans une réunion, cliquez sur un nom puis cochez « Mémoriser cette voix ».</p>"}</div>`;
  $$("[data-p]").forEach(b=>b.onclick=essai(async()=>{if(!confirm("Oublier cette voix ? Le nom reste dans les réunions passées."))return;await api("/api/personnes/"+b.dataset.p,{method:"DELETE"});vueVoix()}))}
/* ---------- installation ---------- */
let I=null,tI;
const go=n=>(n/1e9).toFixed(1).replace(".",",")+" Go";
const jaugeDe=e=>`<div class="jauge"><i style="width:${e.total?Math.min(100,e.fait/e.total*100):0}%"></i></div>`;
async function suitInstall(){clearTimeout(tI);
  try{I=await api("/api/installation")}catch(e){tI=setTimeout(suitInstall,5000);if(!I)throw e;return I}
  const T=[I.dossier,I.ecoute,I.precis,I.redaction],e=T.find(x=>x.actif)||(I.ecoute_prete?null:I.ecoute.erreur&&I.ecoute)||(I.redaction.erreur&&I.redaction)||(I.precis.erreur&&I.precis)||null,b=$("#prog");b.hidden=!e;
  if(e){b.classList.toggle("pb",!e.actif);b.innerHTML=e.actif?`${esc(e.texte)}${e.total?` ${Math.floor(e.fait/e.total*100)} %`:""}${jaugeDe(e)}`:"Installation interrompue. Ouvrir pour réessayer."}
  document.dispatchEvent(new Event("installation"));tI=setTimeout(suitInstall,e?.actif?1000:5000);return I}
addEventListener("pagehide",()=>{fetch("/api/adieu",{method:"POST",headers:{"X-Greffier":"1"},keepalive:true}).catch(()=>{})});
function etatInstall(e){return e.actif?`<p style="margin-bottom:0">${esc(e.texte)}${e.total?`, ${go(e.fait)} sur ${go(e.total)}`:""}</p>${jaugeDe(e)}`:e.erreur?`<p class="note non">${esc(e.erreur)}</p>`:""}
async function horsLigne(kit){const L=await api("/api/installation/liens"),li=f=>`<li><a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.nom)}</a>, ${f.taille>1e8?go(f.taille):Math.round(f.taille/1e6)+" Mo"}${f.present?" (déjà installé)":""}<br><span class="aide" style="word-break:break-all">${esc(f.url)}</span></li>`;
  return `<section class="etape" id="hl" style="margin-top:16px"><h2>Installer sans internet</h2><p>Si les téléchargements automatiques échouent, récupérez les fichiers autrement, puis indiquez leur dossier : disque, clé USB ou partage réseau.</p>
  <details><summary>Fichiers à télécharger à la main</summary><ul>${[...L.ecoute,L.precis,L.ollama].map(li).join("")}</ul><p class="aide">Gardez les noms d'origine, n'ouvrez pas les archives. Le modèle de rédaction ne se télécharge pas à la main : il se trouve dans le kit hors ligne, à créer dans Réglages sur un PC connecté à internet.</p></details>
  <div class="champ"><label for="hd">Dossier contenant les fichiers ou le kit</label><input id="hd" value="${esc(L.dossier)}"></div><button id="hb">Installer depuis ce dossier</button>
  ${kit?`<hr style="border:0;border-top:1px solid var(--trait);margin:20px 0"><h3>Créer un kit hors ligne</h3><p>Copie tout ce qui est installé ici, rédaction comprise, pour un PC sans internet.</p><div class="champ"><label for="kd">Où créer le kit</label><input id="kd" value="${esc(L.dossier)}"></div><button id="kb">Créer le kit</button>`:""}<div id="hr" style="margin-top:14px"></div></section>`}
function brancheHL(){const z=$("#hl"),lance=(b,i,q)=>{if($(b))$(b).onclick=essai(async e=>{e.preventDefault();await api(`/api/installation/${q}/lancer`,{json:{chemin:$(i).value}});await suitInstall()})};lance("#hb","#hd","dossier");lance("#kb","#kd","kit");
  const p=()=>{if(!z.isConnected)return document.removeEventListener("installation",p);const d=I.dossier;$("#hr").innerHTML=d.actif?etatInstall(d):d.erreur?etatInstall(d):d.bilan.length?`<div class="note">${d.bilan.map(esc).join("<br>")}</div>`:"";$$("#hb,#kb").forEach(b=>b.disabled=d.actif)};document.addEventListener("installation",p);p()}
async function vueBienvenue(){const j=jeton,c=await api("/api/conseil"),r=await api("/api/reglages");if(j!==jeton)return;
  if(!I.ecoute_prete&&!I.ecoute.actif&&!I.ecoute.erreur){await api("/api/installation/ecoute",{method:"POST"});await suitInstall()}
  page.innerHTML=`<div class="colonne"><h1>Préparer Greffier</h1><p>À faire une seule fois. Vous pouvez continuer à utiliser le PC pendant les téléchargements, en laissant cette fenêtre ouverte.</p>
  <section class="etape"><h2>Écoute</h2><p>Transcrit les réunions et reconnaît les voix, sans rien envoyer sur internet.</p><div id="e1"></div></section>
  <section class="etape"><h2>Rédaction</h2><p>Une IA lit la transcription et rédige le compte rendu. Où doit-elle travailler ?</p><div id="e2"></div><form id="fc">
   <div class="choix"><label class="radio"><input type="radio" name="ou" value="ollama"><span><b>Sur ce PC</b><span class="aide">Gratuit et confidentiel. ${c.go} Go à télécharger, ${c.libre} Go libres sur le disque.</span><span class="aide">${esc(c.texte)}</span></span></label></div>
   <div class="choix"><label class="radio"><input type="radio" name="ou" value="claude"><span><b>Avec Claude, par internet</b><span class="aide">Plus précis et rapide sur tous les PC. Payant à l'usage, le texte de la réunion est envoyé à Anthropic. Demande une clé API, à créer sur <a href="https://platform.claude.com" target="_blank" rel="noopener">platform.claude.com</a>.</span></span></label><input id="cc" type="password" autocomplete="off" aria-label="Clé API Claude" placeholder="${r.claude_cle_presente?"Clé déjà enregistrée":"Coller la clé API ici"}" style="margin-top:10px"></div>
   <div class="choix"><label class="radio"><input type="radio" name="ou" value="tard"><span><b>Plus tard</b><span class="aide">La transcription, les voix et la recherche fonctionnent déjà sans rédaction.</span></span></label></div>
   <button class="principal" id="bc"></button></form></section><button class="principal large" id="cest" hidden data-va="#/nouvelle">Commencer une réunion</button>${await horsLigne(false)}</div>`;brancheHL();
  const f=$("#fc"),racine=$(".colonne"),maj=()=>{$("#cc").hidden=f.ou.value!=="claude";$("#bc").textContent={ollama:"Installer sur ce PC",claude:"Utiliser Claude",tard:"Continuer sans rédaction"}[f.ou.value]};f.ou.value=c.avis==="oui"?"ollama":"claude";f.onchange=maj;maj();
  let avant="";const peint=()=>{if(!racine.isConnected)return document.removeEventListener("installation",peint);const k=JSON.stringify(I);if(k===avant)return;avant=k;
    $("#e1").innerHTML=I.ecoute_prete?`<p class="fait">Installée</p>`:etatInstall(I.ecoute)+(I.ecoute.erreur?`<button id="r1">Réessayer</button>`:"");if($("#r1"))$("#r1").onclick=essai(async()=>{await api("/api/installation/ecoute",{method:"POST"});await suitInstall()});
    const ok=I.choix_fait&&!I.redaction.actif&&!I.redaction.erreur;$("#e2").innerHTML=ok?`<p class="fait">${choisi}</p>`:etatInstall(I.redaction);if(ok&&I.dossier.bilan.length)$("#e2").innerHTML=`<p class="fait">Prête</p>`;f.hidden=I.redaction.actif||ok;$("#cest").hidden=!(I.ecoute_prete&&(ok||I.redaction.actif))};
  let choisi=r.redacteur==="ollama"?(r.choix_fait==="tard"?"Pas installée. Vous pourrez le faire dans Réglages.":"Installée sur ce PC"):r.redacteur==="claude"?"Claude, par internet":"Mistral, par internet";
  document.addEventListener("installation",peint);peint();
  f.onsubmit=essai(async e=>{e.preventDefault();const v=f.ou.value;
    if(v==="ollama"){choisi="Installée sur ce PC";await api("/api/installation/redaction",{json:{modele:c.modele}})}
    else{if(v==="claude"){if(!$("#cc").value.trim()&&!r.claude_cle_presente)throw new Error("Collez d'abord la clé API Claude.");choisi="Claude, par internet";const d={redacteur:"claude",choix_fait:"1"};if($("#cc").value.trim())d.claude_cle=$("#cc").value.trim();await api("/api/reglages",{json:d})}
      else{choisi="Pas installée. Vous pourrez le faire dans Réglages.";await api("/api/reglages",{json:{choix_fait:"tard"}})}}
    await suitInstall()})}
async function vueReglages(){const[r,o,co]=await Promise.all([api("/api/reglages"),api("/api/ollama"),api("/api/conseil")]);const pret=o.modeles.includes(r.ollama_modele)||o.modeles.includes(r.ollama_modele+":latest");const rad=(n,v,t,d)=>`<label class="radio"><input type="radio" name="${n}" value="${v}" ${r[n]===v?"checked":""}><span><b>${t}</b><span class="aide">${d}</span></span></label>`;
  const ch=(k,l,p="")=>`<div class="champ"><label for="${k}">${l}</label><input id="${k}" name="${k}" value="${esc(r[k])}" placeholder="${p}"></div>`,cle=(k,l)=>`<div class="champ"><label for="${k}">${l}</label><input id="${k}" name="${k}" type="password" autocomplete="off" placeholder="${r[k+"_presente"]?"Clé enregistrée (laisser vide pour la garder)":"Aucune clé"}"></div>`;
  page.innerHTML=`<div class="colonne"><h1>Réglages</h1><form id="fr">
  <fieldset><legend>Transcription</legend>${rad("moteur","local","Sur ce PC, rapide","Rien ne sort du PC. Gratuit. Convient quand chacun a son micro, comme dans Teams."+(r.modeles?"":" À installer."))}${rad("moteur","precis","Sur ce PC, précise","Rien ne sort du PC. Gratuit. Un peu moins d'erreurs avec un seul micro posé sur la table, mais 3 à 4 fois plus lente."+(r.precis_present?"":" À installer."))}${rad("moteur","mistral","Mistral Voxtral, par API","L'audio est envoyé à Mistral. Payant à la minute. Utile si la transcription locale peine.")}<div id="zp">${r.precis_present?"":`<button type="button" id="ip">Installer la transcription précise (1,7 Go)</button>`}<div id="ep" style="margin-top:10px"></div></div></fieldset>
  <fieldset><legend>Rédaction du compte rendu</legend>${rad("redacteur","ollama","Sur ce PC",pret?"Installée. Rien ne sort du PC. Gratuit.":"Pas encore installée. "+esc(co.texte))}${rad("redacteur","claude","Claude, par API","La transcription est envoyée à Anthropic, pas l'audio.")}${rad("redacteur","mistral","Mistral, par API","La transcription est envoyée à Mistral.")}
  <div data-r="ollama">${pret?"":`<p><button type="button" id="inst">Installer la rédaction sur ce PC (${co.go} Go)</button></p>`}<details><summary>Réglages avancés</summary><div class="duo"><div class="champ"><label for="ollama_modele">Modèle Ollama</label><input id="ollama_modele" name="ollama_modele" list="om" value="${esc(r.ollama_modele)}"><datalist id="om">${o.modeles.map(m=>`<option value="${esc(m)}">`).join("")}</datalist><p class="aide">Installés : ${esc(o.modeles.join(", ")||"aucun")}</p></div>${ch("ollama_contexte","Mémoire de lecture (jetons)")}</div><button type="button" id="autre" class="champ">Télécharger ce modèle</button>${ch("ollama_url","Adresse d'Ollama")}</details></div>
  <div data-r="claude">${cle("claude_cle","Clé API Claude")}${ch("claude_modele","Modèle")}</div><div data-r="mistral">${ch("mistral_modele","Modèle de rédaction")}</div><div data-k="mistral">${cle("mistral_cle","Clé API Mistral")}</div></fieldset>
  <fieldset><legend>Vocabulaire</legend><div class="champ"><label for="vocabulaire">Sigles, noms propres, termes métier</label><textarea id="vocabulaire" name="vocabulaire" rows="8" placeholder="CCTP&#10;maîtrise d'œuvre&#10;c'est ces tepées => CCTP">${esc(r.vocabulaire)}</textarea><p class="aide">Un terme par ligne. Pour corriger une erreur récurrente : « mal entendu => bon terme ». S'applique aux prochaines réunions.</p></div></fieldset>
  <button class="principal">Enregistrer les réglages</button></form>${await horsLigne(true)}</div>`;brancheHL();
  const telech=m=>essai(async()=>{await api("/api/installation/redaction",{json:{modele:m()}});await suitInstall();location.hash="#/bienvenue"});
  if($("#inst"))$("#inst").onclick=telech(()=>co.modele);$("#autre").onclick=telech(()=>$("#ollama_modele").value.trim());
  if($("#ip"))$("#ip").onclick=essai(async()=>{await api("/api/installation/precis",{method:"POST"});await suitInstall()});
  {const z=$("#ep"),p=()=>{if(!z.isConnected)return document.removeEventListener("installation",p);const e=I.precis;if(e.actif)z.dataset.v=1;z.innerHTML=etatInstall(e);if(z.dataset.v&&!e.actif&&!e.erreur)vueReglages()};document.addEventListener("installation",p);p()}
  const f=$("#fr"),maj=()=>{$$("[data-r]").forEach(d=>d.hidden=d.dataset.r!==f.redacteur.value);$("[data-k]").hidden=f.redacteur.value!=="mistral"&&f.moteur.value!=="mistral"};f.onchange=maj;maj();
  f.onsubmit=essai(async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(f));for(const k of["claude_cle","mistral_cle"])if(!d[k])delete d[k];if(d.redacteur!=="ollama")d.choix_fait="1";if(d.moteur==="precis"&&!r.precis_present)throw new Error("Installez d'abord la transcription précise.");if(!(+d.ollama_contexte>=8192))throw new Error("La mémoire de lecture doit être d'au moins 8192.");await api("/api/reglages",{json:d});avis("Réglages enregistrés.");vueReglages()})}
route();
