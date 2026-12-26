(()=>{
  const root=document.getElementById("manual-pin");
  const form=root.closest("form");
  const display=document.getElementById("pin-display");
  const count=document.getElementById("pin-count");
  const unlock=form.querySelector("button:not([type=button])");
  let digits="";
  function draw(){
    display.textContent="●".repeat(digits.length)+"○".repeat(8-digits.length);
    count.textContent=digits.length+" of 8 digits entered";
    unlock.disabled=digits.length!==8;
  }
  function press(key){
    if(key==="Clear")digits="";
    else if(key==="Delete"||key==="Backspace")digits=digits.slice(0,-1);
    else if(/^[0-9]$/.test(key)&&digits.length<8)digits+=key;
    draw();
  }
  function stop(event){
    event.preventDefault();
    event.stopPropagation();
  }
  for(const name of ["copy","cut","paste","beforeinput","drop","dragover","dragstart","contextmenu","selectstart"]){
    form.addEventListener(name,stop,true);
  }
  form.addEventListener("mousedown",event=>{if(event.button!==0)stop(event)});
  form.addEventListener("keydown",event=>{
    const key=event.key;
    if(event.metaKey||event.ctrlKey||event.altKey||event.shiftKey){
      if(["v","c","x","insert","delete"].includes(key.toLowerCase()))stop(event);
      return;
    }
    if(!event.isTrusted)return;
    if(key==="Enter"&&event.target===display){
      stop(event);
      if(!unlock.disabled)form.requestSubmit(unlock);
    }else if(/^[0-9]$/.test(key)||key==="Backspace"||key==="Delete"||key==="Escape"){
      stop(event);
      if(!event.repeat)press(key==="Escape"?"Clear":key);
    }
  });
  root.querySelectorAll("[data-pin-key]").forEach(button=>{
    button.addEventListener("click",event=>{
      if(event.isTrusted)press(button.dataset.pinKey);
    });
  });
  form.addEventListener("submit",event=>{if(digits.length!==8)stop(event)});
  form.addEventListener("formdata",event=>event.formData.set("password",digits));
  window.addEventListener("pagehide",()=>press("Clear"));
  draw();
  display.focus();
})();
