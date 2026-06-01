import socket
import threading
import secrets
from collections import defaultdict
import os
from dotenv import load_dotenv

load_dotenv()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "5050"))

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.bind((HOST, PORT))
server.listen()

rooms = defaultdict(set)        # room -> connections
room_users = defaultdict(set)   # room -> set of usernames
conn_room = {}                  # connection -> room
room_pass = {}                  # room -> passphrase
conn_user = {}                  # connection -> username
lock = threading.Lock()

def disc(conn):
    try:
        conn.close()
    except Exception:
        pass

def broadcast(data, sender):
    room = conn_room.get(sender)
    if room is None:
        return

    with lock:
        targets = [c for c in rooms[room] if c != sender]

    for client in targets:
        client.sendall(data)

def recv_exact(conn, size):
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            return None
        data += chunk
    return data

def recv_frame(conn):
    length_bytes = recv_exact(conn, 4)
    if not length_bytes:
        return None
    length = int.from_bytes(length_bytes, "big")
    payload = recv_exact(conn, length)
    if not payload:
        return None
    return length_bytes, payload  # bytes

def send_frame(conn, text: str):
    msg = text.encode()
    conn.sendall(len(msg).to_bytes(4, "big") + msg)

def send_msg_to_room(room, text, exclude_conn=None):
    with lock:
        targets = [c for c in rooms.get(room, set()) if c != exclude_conn] #get all client connections

    for client in targets: 
        try:
            send_frame(client, f"MSG|{text}")
        except Exception:
            pass

def join_room(conn, room, username, addr):
    with lock:
        is_new = (room not in room_pass)
        # Enforce username uniqueness for existing rooms
        if not is_new and username in room_users[room]:
            send_frame(conn, f"MSG|Username '{username}' is already in use in room '{room}'. Disconnecting.")
            return False
        if is_new:
            # Create room passphrase
            room_pass[room] = secrets.token_urlsafe(5)
        passphrase = room_pass[room]

    if is_new:
    # First user to Room: Autojoin and tell them passphrase
        with lock:
            rooms[room].add(conn)
            room_users[room].add(username)
            conn_room[conn] = room
            conn_user[conn] = username
            
        print(f"{addr} joined NEW room {room} as {username}, passphrase={passphrase}")
        send_frame(conn, f"MSG|Room created. Passphrase: {passphrase}")
        send_frame(conn, "MSG|Share that passphrase with others to join.")
        send_frame(conn, f"MSG|OK. Joined room {room} as {username}")
        send_user_list(room)
        return True
        
    # Existing room: Collect username and challenge connection
    send_frame(conn, f"ASK|Enter passphrase for room {room}:")
    # Expect a framed reply like "PASS|<theirpass>"
    reply_bytes = recv_frame(conn)
    if not reply_bytes:
        return False
    reply = reply_bytes[1].decode(errors="replace").strip()

    if not reply.startswith("PASS|"):
        print(reply)
        send_frame(conn, "MSG|Invalid response. Expected PASS|<passphrase>")
        return False
    
    supplied = reply.split("|", 1)[1]

    if supplied != passphrase:
        send_frame(conn, "MSG|Wrong passphrase. Disconnecting.")
        return False
    
    with lock:
        rooms[room].add(conn)
        room_users[room].add(username)
        conn_room[conn] = room
        conn_user[conn] = username
    
    print(f"{addr} joined EXISTING room {room} as {username} (authenticated)")
    send_frame(conn, f"MSG|OK. Joined room {room} as {username}")
    send_msg_to_room(room, f"{username} joined the room", exclude_conn=conn)
    send_user_list(room)
    return True

def join_single_room(conn, username, addr):
    room = "__single_" + secrets.token_urlsafe(16)

    with lock:
        rooms[room].add(conn)
        room_users[room].add(username)
        conn_room[conn] = room
        conn_user[conn] = username

    print(f"{addr} joined PRIVATE room {room}")
    send_frame(conn, "MSG|OK. Joined private room")
    send_user_list(room)
    return True

def send_user_list(room):
    with lock:
        users = room_users.get(room, set()) ## get the users from the specified room 
        targets = list(rooms.get(room, set())) ##get the connections so we can send out the list

    payload = "USERS|" + ",".join(users)
    for client in targets: ##send each client the list of users 
        try:
            send_frame(client, payload)
        except Exception:
            pass

def handle_client(conn, addr):
    print("Client connected:", addr)

    # ---- receive JOIN ----
    frame = recv_frame(conn)
    if frame is None:
        disc(conn)
        return
#####
    text = frame[1].decode(errors="replace").strip()

    if text.startswith("JOIN_SINGLE|"):
        parts = text.split("|", 1)
        if len(parts) != 2 or not parts[1].strip():
            print("Invalid private join from", addr, repr(text))
            send_frame(conn, "MSG|Invalid join format. Expected JOIN_SINGLE|<username>")
            disc(conn)
            return

        username = parts[1].strip()
        ok = join_single_room(conn, username, addr)
        room = conn_room.get(conn)

    elif text.startswith("JOIN|"):
        parts = text.split("|", 2)
        if len(parts) != 3:
            print("Invalid join from", addr, repr(text))
            send_frame(conn, "MSG|Invalid join format. Expected JOIN|<room>|<username>")
            disc(conn)
            return

        room = parts[1].strip()
        username = parts[2].strip()

        if not room or not username:
            print("Invalid join from", addr, repr(text))
            send_frame(conn, "MSG|Room and username cannot be empty")
            disc(conn)
            return
        
        if room.startswith("__single_"):
            send_frame(conn, "MSG|Cannot join private room.")
            disc(conn)
            return

        ok = join_room(conn, room, username, addr)

    else:
        print("Invalid join from", addr, repr(text))
        disc(conn)
        return
#####
    if not ok:
        disc(conn)
        return

    # ---- receive clipboard data ----
    while True:
        try:
            frame = recv_frame(conn)
            if frame is None:
                break
            msg = frame[0] + frame[1]
            broadcast(msg, conn)
            username = conn_user.get(conn,"Unknown")
            current_room = conn_room.get(conn,"Unknown")
            print(f"{username} sent data to room {room}: {msg}")

        except Exception:
            break

    print(f"Client disconnected: {addr} ({conn_user.get(conn, 'Unknown')})")
    
    room_empty = False
    with lock:
        #remove this conneciton from room mapping
        r = conn_room.pop(conn, None)
        #remove this conneciton from username mapping
        username = conn_user.pop(conn,None)
        #if connection was in a valid room, remove it from that rooms set of clients
        if r and conn in rooms[r]:
            rooms[r].remove(conn)
        #if user was tracked in the room's user list, remove their username 
        if r and username and username in room_users[r]:
            room_users[r].remove(username)
        #see if the room is empty yet
        if r:
            room_empty = (len(rooms[r]) == 0)
            
            #nobody is left, delete the room and its data
            if room_empty:
                del rooms[r]
                room_pass.pop(r, None)
                room_users.pop(r, None)
                print(f"Room {r} deleted (was empty)")

    
    if r and username and not room_empty:
        #tell others this person left
        send_msg_to_room(r, f"{username} left the room")
        #send updated user list
        send_user_list(r)

    disc(conn)

    

try:
    while True:
        conn, address = server.accept() # conn is the client connection socket
        thread = threading.Thread(target=handle_client, args=(conn, address))
        thread.start()
except KeyboardInterrupt:
    print("\nShutting down server...")

    # Close all client connections
    with lock:
        for conns in rooms.values():
            for conn in list(conns):
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass

    server.close()  # This unbinds the port
    print("Server stopped.")