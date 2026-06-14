var speed = 0;
var speedIndex = 0;
var speedMappings = [350, 300, 250, 175, 125, 100, 70, 40, 20];
var isScrolling = 0;

// https://www.w3schools.com/js/js_random.asp
//
// Returns a random integer between min (inclusive) and max (inclusive)
function getRandomInt(min, max) 
{
    return Math.floor(Math.random() * (max - min + 1)) + min;
}

function goHome()
{
    window.scrollTo(0,0);        
}

function goHomeSplit()
{
    window.location.href = "index.html";
}

function randomSong()
{
    var maxIndex = songLinks.length - 1;
    var minIndex = 0;
    var i = getRandomInt(minIndex, maxIndex);    
    window.location.href = songLinks[i];
}

function startScroll()
{
    scroll(5);
}
    
function scroll(a_speedIndex)
{    
    speedIndex = a_speedIndex;
    
    document.getElementById('button_rewind').style.visibility = "visible";
    
    document.getElementById('button_pause').style.zIndex = "1";
    document.getElementById('button_play').style.zIndex = "0";
	
    document.getElementById('button_ff').style.zIndex = "1";
    document.getElementById('button_home').style.zIndex = "0";	
    
    speed = speedMappings[speedIndex];
	
    // Stop any processes before starting a new one...	
    if (typeof bTmp != "undefined")
    {
        clearInterval(bTmp);
    }
    bTmp = setInterval(scrollFW,speed);
	isScrolling = 1;
}

function scrollFaster()
{
    if (!isScrolling) return;
    if (speedIndex >= speedMappings.length)
    {
        return;
    }
    else
    {
        scroll(speedIndex+1);    
    }    
}

function scrollSlower()
{
    if (!isScrolling) return;
    if (speedIndex <= 0)
    {
        return;
    }
    else
    {
        scroll(speedIndex-1);    
    }    
}

function handleKeyPress(e)
{
	// console.log( "Key handler called" );
    
    if (e.altKey || e.ctrlKey) return;
    
    // Space
	if (e.charCode === 32 || e.keyCode === 32) {
        e.preventDefault();
        toggleScroll();        
    }
    
    // Right arrow
    else if (e.charCode == 39 || e.keyCode == 39)
    {
        e.preventDefault();
        scrollFaster();
    }
    
    // Left arrow
    else if (e.charCode == 37 || e.keyCode == 37)
    {
        e.preventDefault();
        scrollSlower();
    }    
    
    // R
    else if (e.charCode == 82 || e.keyCode == 82)
    {
        // e.preventDefault();
        randomSong();
    }
	
	// H
    else if (e.charCode == 72 || e.keyCode == 72)
    {
        // e.preventDefault();
        goHome();
    }

	// C
    else if (e.charCode == 67 || e.keyCode == 67)
    {
        // e.preventDefault();
        showGuitarChallenge();
    }
}

function handleKeyPressSplit(e)
{
	// console.log( "Key handler called" );
    
    if (e.altKey || e.ctrlKey) return;
    
    // Space
	if (e.charCode === 32 || e.keyCode === 32) {
        e.preventDefault();
        toggleScroll();        
    }
    
    // Right arrow
    else if (e.charCode == 39 || e.keyCode == 39)
    {
        e.preventDefault();
        scrollFaster();
    }
    
    // Left arrow
    else if (e.charCode == 37 || e.keyCode == 37)
    {
        e.preventDefault();
        scrollSlower();
    }    
    
    // R
    else if (e.charCode == 82 || e.keyCode == 82)
    {
        // e.preventDefault();
        randomSong();
    }
	
	// H
    else if (e.charCode == 72 || e.keyCode == 72)
    {
        // e.preventDefault();
        goHomeSplit();
    }

	// C
    else if (e.charCode == 67 || e.keyCode == 67)
    {
        // e.preventDefault();
        showGuitarChallenge();
    }
}

function scrollFW()
{
	if (isAtBottom() == false)
	{
		window.scrollBy(0,1);
	}
    else 
    {
		stopScroll();
	}
}

function toggleScroll()
{
	if (isScrolling)
        stopScroll();
	else
		scroll(speedIndex);
}
	
function stopScroll()
{
    clearInterval(bTmp);
    document.getElementById('button_rewind').style.visibility = "hidden";
    document.getElementById('button_pause').style.zIndex = "0";
    document.getElementById('button_play').style.zIndex = "1";	
    
    document.getElementById('button_ff').style.zIndex = "0";
    document.getElementById('button_home').style.zIndex = "1";	   
	isScrolling = 0;
}

function isAtBottom()
{
    var a,b,c;
    a=document.documentElement.scrollHeight;
    b=document.documentElement.scrollTop;
    c=document.documentElement.clientHeight
    return ((a-b)<=c);
}