try{var dropdownMenus=document.querySelectorAll(".dropdown-menu.stop");dropdownMenus.forEach(function(e){e.addEventListener("click",function(e){e.stopPropagation()})})}catch(e){}try{lucide.createIcons()}catch(e){}try{var themeColorToggle=document.getElementById("light-dark-mode");themeColorToggle&&themeColorToggle.addEventListener("click",function(e){"light"===document.documentElement.getAttribute("data-bs-theme")?document.documentElement.setAttribute("data-bs-theme","dark"):document.documentElement.setAttribute("data-bs-theme","light")})}catch(e){}try{var collapsedToggle=document.querySelector(".mobile-menu-btn");const h=document.querySelector(".startbar-overlay"),changeSidebarSize=(collapsedToggle?.addEventListener("click",function(){"collapsed"==document.body.getAttribute("data-sidebar-size")?document.body.setAttribute("data-sidebar-size","default"):document.body.setAttribute("data-sidebar-size","collapsed")}),h&&h.addEventListener("click",()=>{document.body.setAttribute("data-sidebar-size","collapsed")}),()=>{310<=window.innerWidth&&window.innerWidth<=1440?document.body.setAttribute("data-sidebar-size","collapsed"):document.body.setAttribute("data-sidebar-size","default")});window.addEventListener("resize",()=>{changeSidebarSize()}),changeSidebarSize()}catch(e){}try{const k=document.querySelectorAll('[data-bs-toggle="tooltip"]'),l=[...k].map(e=>new bootstrap.Tooltip(e));var popoverTriggerList=[].slice.call(document.querySelectorAll('[data-bs-toggle="popover"]')),popoverList=popoverTriggerList.map(function(e){return new bootstrap.Popover(e)})}catch(e){}try{changeSidebarSize(),window.addEventListener("resize",changeSidebarSize),window.addEventListener("resize",()=>{changeSidebarSize()}),changeSidebarSize()}catch(e){}function windowScroll(){var e=document.getElementById("topbar-custom");null!=e&&(50<=document.body.scrollTop||50<=document.documentElement.scrollTop?e.classList.add("nav-sticky"):e.classList.remove("nav-sticky"))}window.addEventListener("scroll",e=>{e.preventDefault(),windowScroll()});const initVerticalMenu=()=>{var e=document.querySelectorAll(".navbar-nav li .collapse");document.querySelectorAll(".navbar-nav li [data-bs-toggle='collapse']").forEach(e=>{e.addEventListener("click",function(e){e.preventDefault()})}),e.forEach(e=>{e.addEventListener("show.bs.collapse",function(t){const o=t.target.closest(".collapse.show");document.querySelectorAll(".navbar-nav .collapse.show").forEach(e=>{e!==t.target&&e!==o&&new bootstrap.Collapse(e).hide()})})}),document.querySelector(".navbar-nav")&&(document.querySelectorAll(".navbar-nav a").forEach(function(t){var e=window.location.href.split(/[?#]/)[0];if(t.href===e){t.classList.add("active"),t.parentNode.classList.add("active");let e=t.closest(".collapse");for(;e;)e.classList.add("show"),e.parentElement.children[0].classList.add("active"),e.parentElement.children[0].setAttribute("aria-expanded","true"),e=e.parentElement.closest(".collapse")}}),setTimeout(function(){var e,a,n,r,c,l,t=document.querySelector(".nav-item li a.active");function d(){e=l+=20,t=r,o=c;var e,t,o=(e/=n/2)<1?o/2*e*e+t:-o/2*(--e*(e-2)-1)+t;a.scrollTop=o,l<n&&setTimeout(d,20)}null!=t&&(e=document.querySelector(".main-nav .simplebar-content-wrapper"),t=t.offsetTop-300,e)&&100<t&&(n=600,r=(a=e).scrollTop,c=t-r,l=0,d())},200))};initVerticalMenu();



document.addEventListener('DOMContentLoaded', function() {
    const dropArea = document.getElementById('drop-area');
    const fileInput = document.getElementById('file-input');
    const uploadForm = document.getElementById('upload-form');
    const progressBar = document.querySelector('.progress-bar');
    const previewContainer = document.querySelector('.preview-container');
    const previewContent = document.getElementById('preview-text');
    const uploadProgress = document.getElementById('upload-progress');
    const nextButton = document.getElementById('next-button');
    
    // Highlight drop area on dragover
    ['dragenter', 'dragover'].forEach(eventName => {
        dropArea.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropArea.classList.add('bg-primary-subtle');
        });
    });
    
    ['dragleave', 'drop'].forEach(eventName => {
        dropArea.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropArea.classList.remove('bg-primary-subtle');
        });
    });
    
    // Handle file drop
    dropArea.addEventListener('drop', (e) => {
        const files = e.dataTransfer.files;
        handleFiles(files);
    });
    
    // Handle file selection via "Browse Files"
    fileInput.addEventListener('change', (e) => {
        const files = e.target.files;
        handleFiles(files);
    });
    
    function handleFiles(files) {
        const file = files[0];
        if (file) {
            previewFile(file);
            uploadFile(file);
        }
    }
    
    function previewFile(file) {
        previewContainer.classList.remove('d-none');
        previewContent.textContent = "Loading preview...";
    }
    
    function uploadFile(file) {
        const formData = new FormData(uploadForm);
        formData.append('file', file);
        
        const xhr = new XMLHttpRequest();
        xhr.open('POST', uploadForm.action, true);
        
        xhr.upload.onprogress = function(e) {
            const percent = (e.loaded / e.total) * 100;
            progressBar.style.width = percent + '%';
            uploadProgress.classList.remove('d-none');
        };
        
        xhr.onload = function() {
            if (xhr.status === 200) {
                const response = JSON.parse(xhr.responseText);
                if (response.status === 'success') {
                    previewContent.textContent = response.preview;
                    nextButton.classList.remove('d-none');
                    nextButton.addEventListener('click', () => {
                        window.location.href = response.redirect_url;
                    });
                } else {
                    alert(response.error);
                }
            } else {
                alert('Upload failed. Please try again.');
            }
        };
        
        xhr.onerror = function() {
            alert('An error occurred while uploading the file.');
        };
        
        xhr.send(formData);
    }
});