const dot = document.getElementById('dot');
const statusText = document.getElementById('status');
const messages = document.getElementById('messages');
const form = document.getElementById('form');
const usernameInput = document.getElementById('username');
const messageInput = document.getElementById('message');
const sendButton = document.getElementById('send');

let socket;
let joined = false;
let username = localStorage.getItem('chatUsername') || '';
usernameInput.value = username;

function setStatus(text, connected) {
  statusText.textContent = text;
  dot.classList.toggle('connected', connected);
  messageInput.disabled = !connected;
  sendButton.disabled = !connected;
}

function addMessage(data) {
  const item = document.createElement('article');
  item.className = 'message';

  if (data.type === 'system') {
    item.classList.add('system');
    item.textContent = data.message;
  } else {
    if (data.username === username) item.classList.add('mine');
    const name = document.createElement('span');
    name.className = 'name';
    name.textContent = data.username;
    const text = document.createElement('span');
    text.textContent = data.message;
    item.append(name, text);
  }

  messages.appendChild(item);
  messages.scrollTop = messages.scrollHeight;
}

function joinIfReady() {
  username = usernameInput.value.trim();
  if (joined) return true;
  if (!username || socket.readyState !== WebSocket.OPEN) return false;
  localStorage.setItem('chatUsername', username);
  socket.send(JSON.stringify({ type: 'join', username }));
  joined = true;
  return true;
}

function connect() {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  socket = new WebSocket(`${scheme}://${location.host}/ws`);

  socket.addEventListener('open', () => {
    setStatus('Connected', true);
    joinIfReady();
    messageInput.focus();
  });

  socket.addEventListener('message', (event) => {
    addMessage(JSON.parse(event.data));
  });

  socket.addEventListener('close', () => {
    joined = false;
    setStatus('Disconnected. Reconnecting...', false);
    setTimeout(connect, 1200);
  });
}

usernameInput.addEventListener('change', () => {
  if (!joined && socket.readyState === WebSocket.OPEN) joinIfReady();
});

form.addEventListener('submit', (event) => {
  event.preventDefault();
  if (!joinIfReady()) return;

  const message = messageInput.value.trim();
  if (!message) return;

  socket.send(JSON.stringify({ type: 'message', message }));
  messageInput.value = '';
  messageInput.focus();
});

connect();
